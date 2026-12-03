"""
The Learnova pipeline, decoupled from any UI.

This module contains **zero** Streamlit/FastAPI imports. Both frontends drive
the same code path and differ only in how they render ``StageEvent`` progress.

The run is split into two halves so an editable markdown review step can sit
between them:

    build_markdown(...)   →  MarkdownDocument   (fast; user may edit the text)
    generate(...)         →  PipelineResult     (slow; LLM + rendering)

``run_all()`` chains both for callers that do not want the review step.
"""

from __future__ import annotations

import hashlib
import os
import re
import time
from dataclasses import dataclass, field, replace
from typing import Any, Callable, Dict, List, Optional

from learnova.config import DEFAULT_QUIZ_FREQUENCY
from learnova.pipeline.density import DEFAULT_DENSITY
from learnova.logging_config import logger

# Progress callback: (stage_name, status, fraction_complete, detail)
ProgressFn = Callable[[str, str, float, str], None]

# Below roughly one short paragraph of real text there is nothing to build a
# deck from, and continuing produces a deck whose only content slide reads
# "Page 1" — indistinguishable from a renderer bug.
_MIN_EXTRACTED_CHARS = 120

# Marker wrapping a figure's OCR text inside a chunk. The layout classifier and
# visual selector read it; every bulletiser strips it (textutils.strip_ocr_block).
_OCR_OPEN = "<<FIGURE_TEXT>>"
_OCR_CLOSE = "<<END_FIGURE_TEXT>>"

STAGES: List[str] = [
    "convert",
    "chunk",
    "vision_ocr",
    "index",
    "layout",
    "visual_plan",
    "visual_data",
    "expand",
    "enhance",
    "density",
    "quiz",
    "illustrate",
    "labs",
    "score",
    "build_pptx",
    "build_html",
]


@dataclass
class PipelineConfig:
    """Everything the pipeline needs that is not the document itself."""

    theme_id: str = "auto"
    # User-chosen palette/typography from the studio UI:
    #   {"primary": "#...", "secondary": "#...", "background": "#...",
    #    "font_id": "anton_poppins"}
    # When present it overrides theme_id entirely.
    theme_spec: Optional[Dict[str, Any]] = None
    quiz_frequency: int = DEFAULT_QUIZ_FREQUENCY
    # Explicit 1-indexed content-slide numbers to drop a checkpoint AFTER. When
    # set, overrides quiz_frequency and forces a standalone quiz slide.
    quiz_positions: Optional[List[int]] = None
    # "inline" = a band at the foot of a slide; "slide" = a dedicated
    # interactive checkpoint slide.
    quiz_style: str = "slide"
    textbook_mode: bool = False
    enable_vision_ocr: bool = True
    enable_quizzes: bool = True
    # Draw concept illustrations where the policy says an image adds meaning (offline vector engine).
    enable_illustrations: bool = True
    image_mode: str = "auto"            # auto (AI image when a key is set, else vector) | vector | ai | off
    build_pptx: bool = True
    build_html: bool = True
    prefer_anydoc: bool = True
    use_cache: bool = True
    # Deterministic flowchart/table/KPI detection from the intelligence engine.
    enable_visual_planner: bool = True
    # How much text belongs on one slide: "low" | "medium" | "heavy".
    # Drives bullet counts, trimming, and when a slide overflows to the next.
    text_density: str = DEFAULT_DENSITY
    # Pedagogical enrichment (examples, analogies, revision points). LLM-backed,
    # so it is skipped automatically at low density or with no provider.
    enable_enhancement: bool = True
    # "preserve" (default): keep every word, then split long sections / enrich short ones — nothing is summarised.
    # "compress" is the legacy summarising path; "expand" teaches a short typed outline step by step.
    content_mode: str = "preserve"
    # How much text a slide carries in preserve mode: compact (fewer, denser) | balanced | detailed (more, lighter, more visuals).
    slide_detail: str = "balanced"


@dataclass
class StageEvent:
    name: str
    status: str          # "running" | "ok" | "failed" | "skipped"
    seconds: float = 0.0
    detail: str = ""


@dataclass
class PipelineResult:
    source_name: str
    markdown: str = ""
    converter: str = ""
    parsed_units: List[dict] = field(default_factory=list)
    chunks: List[dict] = field(default_factory=list)
    improved: List[dict] = field(default_factory=list)
    quizzes: List[dict] = field(default_factory=list)
    final_deck: List[dict] = field(default_factory=list)
    scores: Dict[str, Any] = field(default_factory=dict)
    pptx_bytes: Optional[bytes] = None
    html_bytes: Optional[bytes] = None
    stages: List[StageEvent] = field(default_factory=list)
    total_seconds: float = 0.0
    density_profile: str = DEFAULT_DENSITY

    def summary(self) -> dict:
        """JSON-safe summary (no raw bytes) for API responses and logging."""
        return {
            "source_name": self.source_name,
            "converter": self.converter,
            "slide_count": len(self.final_deck),
            "quiz_count": len(self.quizzes),
            "overall_score": self.scores.get("overall_score", 0),
            "density_profile": self.density_profile,
            "has_pptx": self.pptx_bytes is not None,
            "has_html": self.html_bytes is not None,
            "total_seconds": round(self.total_seconds, 2),
            "stages": [
                {"name": s.name, "status": s.status,
                 "seconds": round(s.seconds, 2), "detail": s.detail}
                for s in self.stages
            ],
        }


class _StageRunner:
    """Times each stage, reports progress, and records the outcome."""

    def __init__(self, result: PipelineResult, progress: Optional[ProgressFn]):
        self.result = result
        self.progress = progress
        self._index = 0

    def _emit(self, name: str, status: str, detail: str) -> None:
        if self.progress:
            fraction = self._index / len(STAGES)
            try:
                self.progress(name, status, fraction, detail)
            except Exception:  # a broken UI callback must never kill the run
                logger.debug("progress callback raised", exc_info=True)

    def run(self, name: str, fn: Callable[[], Any], *,
            critical: bool = False, skip: bool = False, skip_reason: str = "") -> Any:
        self._index += 1
        if skip:
            self.result.stages.append(StageEvent(name, "skipped", 0.0, skip_reason))
            self._emit(name, "skipped", skip_reason)
            return None

        self._emit(name, "running", "")
        started = time.time()
        try:
            value = fn()
        except Exception as exc:
            elapsed = time.time() - started
            self.result.stages.append(StageEvent(name, "failed", elapsed, str(exc)))
            self._emit(name, "failed", str(exc))
            logger.error("[pipeline] FAILURE %s (%.2fs): %s", name, elapsed, exc)
            if critical:
                raise
            return None

        elapsed = time.time() - started
        self.result.stages.append(StageEvent(name, "ok", elapsed))
        self._emit(name, "ok", "")
        logger.info("[pipeline] SUCCESS %s (%.2fs)", name, elapsed)
        return value


# ── Half 1: document → markdown ───────────────────────────────────────────────
def build_markdown(
    path: str,
    source_name: Optional[str] = None,
    config: Optional[PipelineConfig] = None,
):
    """Convert a document to the markdown IR. Cheap; safe to call eagerly."""
    from learnova.parsers.markdown_converter import convert_to_markdown

    config = config or PipelineConfig()
    return convert_to_markdown(
        path,
        source_name=source_name,
        textbook_mode=config.textbook_mode,
        use_cache=config.use_cache,
        prefer_anydoc=config.prefer_anydoc,
    )


# ── Half 2: markdown → deck ───────────────────────────────────────────────────
_ACRONYMS = {"ml", "nlp", "wsd", "pos", "hmm", "cyk", "ai", "ds", "ipcv", "bi", "cnn", "rnn", "lstm", "sql", "os", "dbms",
             "iot", "ui", "ux", "api", "svm", "knn", "pca", "lda", "gan", "llm", "rl", "dl", "cv", "ir", "ie", "mt"}
_SMALL = {"a", "an", "and", "as", "at", "by", "for", "in", "of", "on", "or", "the", "to", "vs", "with"}
_GENERIC_WORD = r"(?:lecture|lec|notes?|slides?|ppt|deck|document|doc|handout|module|unit|chapter|part|week|lab|final|v\d+|\d+)"


def _smart_case(name: str) -> str:
    """"ml lab linear regression" -> "ML Lab Linear Regression"; words already capitalised are kept."""
    import re as _re

    words = name.split()
    out = []
    for i, w in enumerate(words):
        core = w.lower().strip("()")
        if core in _ACRONYMS or (2 <= len(core) <= 4 and core.isalpha() and not _re.search(r"[aeiouy]", core)):
            out.append(w.upper())
        elif any(c.isupper() for c in w):
            out.append(w)
        elif i and core in _SMALL:
            out.append(w)
        else:
            out.append(w[:1].upper() + w[1:])
    return " ".join(out)


def _expand_acronym(acr: str, markdown: str) -> str:
    """"wsd" + "... Word Sense Disambiguation (WSD) ..." -> "Word Sense Disambiguation"."""
    import re as _re

    n = len(acr)
    if not (2 <= n <= 6 and acr.isalpha()):
        return ""
    pat = r"((?:[A-Za-z][\w-]*\s+){%d}[A-Za-z][\w-]*)\s*\(\s*%s\s*\)" % (n - 1, _re.escape(acr))
    for m in _re.finditer(pat, markdown or "", flags=_re.I):
        words = m.group(1).split()
        if "".join(w[0] for w in words).lower() == acr.lower():
            return " ".join(w[:1].upper() + w[1:] for w in words)
    return ""


def _title_like(head: str) -> bool:
    """A heading that can name a whole deck: a few words of prose, not a number dump, code, prompt, a stub like
    "The Lesk" or a generic label ("Module 4", "Contents", "Introduction")."""
    import re as _re

    words = head.split()
    if _re.fullmatch(r"(?i)(?:(?:module|unit|chapter|part|lecture|week|section)\s*[\dIVX]+\W*)+|contents?|agenda|outline|"
                     r"introduction|overview|index|syllabus|summary|references|thank you", head.strip()):
        return False
    if len(words) == 2 and words[0].lower() in {"the", "a", "an"}:
        return False
    return (2 <= len(words) <= 12 and len(head) <= 70 and not _re.search(r"[=|{}<>\[\]]|\d{3,}|\d+\.\d+", head)
            and not _re.match(r"(?i)(enter|input|output|print|import|step|page|slide|figure|table|section)\b", head))


def _plain_prose(imp: dict, body: List[str]) -> bool:
    """Only ordinary prose points take the AI's explanation as extra points. Equations, numbered steps, code and an
    agenda keep it in the separate "In plain words" box: appended to a derivation it became steps 5-8 of a worked
    example ("Example: Dividing a stack of books…" as a step)."""
    if imp.get("is_agenda") or imp.get("is_outcomes") or imp.get("is_glossary") or imp.get("is_summary") or imp.get("is_activity"):
        return False
    structured = sum(1 for b in body if re.search(r"[=^]|\bO\(|^\s*(?:step\s*\d+|\d+[.)])|[{};]\s*$|\bfor\b.+\bin\b", b, re.I))
    return structured == 0


def deck_title(source_name: str, markdown: str) -> str:
    """A title for the deck from the file name: download copies "(3)", underscores and extensions dropped, acronyms in
    capitals. A bare acronym is spelled out from the document ("wsd" -> "Word Sense Disambiguation"); a name that is
    only a code or a generic word ("lecture", "Module 5 slides") gives way to the document's first title-like heading,
    and a topic word plus generic words ("lesk_lecture") to a heading that contains the topic word."""
    import re as _re

    name = _re.sub(r"\.(pdf|pptx?|docx?|md|txt)$", "", str(source_name or ""), flags=_re.I)
    name = _re.sub(r"\s*\(\d+\)\s*|_+", " ", name)
    name = _re.sub(r"^\d+[.)]\s*", "", name)
    name = _re.sub(r"\*\*|__|^#+\s*", "", name)                              # markdown marks are never part of a title
    name = _re.sub(r"\s+", " ", name).strip(" -*")
    if name.isupper() and len(name) > 5 and " " in name:                    # a cover in capitals: "SYNTAX ANALYSIS"
        name = name.title()
    heads = [l.lstrip("#").strip() for l in (markdown or "").splitlines() if _re.match(r"#{1,3}\s+\S", l)]
    heads = [_re.sub(r"\*\*|__", "", h).strip() for h in heads]
    titles = [_re.split(r"\s*:\s+", h)[0].strip() if len(h) > 70 else h for h in heads]
    titles = [h.title() if h.isupper() else h for h in titles if _title_like(h)]
    if name and " " not in name:
        spelled = _expand_acronym(name, markdown)
        if spelled:
            return spelled
    core = _re.sub(r"(?i)\b%s\b" % _GENERIC_WORD, " ", name)
    core = _re.sub(r"[\s-]+", " ", core).strip()
    if not core or _re.fullmatch(r"[A-Za-z]{0,3}\d+\w*", core):           # only generic words or a code ("S029")
        return titles[0] if titles else (_smart_case(name) or "Lecture")
    if len(core.split()) == 1 and core.lower() != name.lower():                # "lesk_lecture": a topic word + generic words
        from collections import Counter as _Counter

        spelled = _expand_acronym(core, markdown)                              # "wsd notes" -> the spelled-out acronym
        if spelled:
            return spelled
        common = _Counter(titles).most_common(1)
        if common and common[0][1] >= 4 and common[0][1] >= 0.15 * len(titles):   # the heading most slides carry
            return common[0][0]
        esc = _re.escape(core)
        pairs = _re.findall(r"(?i)\b(%s(?:'s)?\s+[a-z]{4,}|[a-z]{4,}\s+%s)\b" % (esc, esc), markdown or "")
        stop = _SMALL | {"this", "that", "with", "from", "which", "using", "uses", "where", "when", "what"}
        pairs = [_re.sub(r"'s\b", "", p).lower() for p in pairs if not any(w.lower().rstrip("'s") in stop for w in p.split())]
        lead = [p for p in pairs if p.startswith(core.lower())]                 # "Lesk algorithm" over "simplified Lesk"
        if lead:
            best, n = _Counter(lead).most_common(1)[0]
            if n >= 3:
                return _smart_case(best)
        hit = next((h for h in titles if len(h.split()) <= 4 and _re.match(r"(?i)(?:the\s+)?%s\b" % esc, h)), "")
        if hit:
            return hit
    return _smart_case(name)


def generate(
    markdown_doc,
    config: Optional[PipelineConfig] = None,
    progress: Optional[ProgressFn] = None,
) -> PipelineResult:
    """
    Run every stage from the markdown IR through to rendered artifacts.

    ``markdown_doc`` is a ``MarkdownDocument``; its ``markdown`` field may have
    been edited by the user since ``build_markdown`` produced it.
    """
    config = config or PipelineConfig()
    from learnova.ai.escalation import STATS as _esc_stats

    _esc_stats.clear()                                   # per-deck count of what went to the model and what stayed offline
    _dna = (getattr(markdown_doc, "meta", None) or {}).get("dna")
    if _dna and config.theme_id == "auto" and not config.theme_spec:
        # a converted slide deck keeps the colours of the deck it came from (text and headings re-checked for contrast)
        try:
            from learnova.analysis.source_dna import to_theme_spec

            config.theme_spec = to_theme_spec(_dna)
        except Exception:
            logger.warning("source colour DNA unavailable", exc_info=True)
    from learnova.ai.improver import improve_chunks
    from learnova.ai.quiz_gen import generate_quizzes, interleave_quizzes_into_slides
    from learnova.parsers.markdown_converter import (
        attach_assets_to_units,
        sections_to_parsed_dicts,
        split_sections,
    )
    from learnova.pipeline.density import apply_density, get_profile
    from learnova.pipeline.enhancer import enhance_deck
    from learnova.pipeline.visual_planner import enrich_deck
    from learnova.rag.chunker import chunk_parsed_data, merge_chunks_by_section
    from learnova.rendering.subprocess_builder import build_html_safe, build_pptx_safe
    from learnova.scoring.scorer import score_all_slides

    config = config or PipelineConfig()

    # Short typed input is a lesson outline the user wants *taught*, not a long
    # document to compress. When they left the defaults, switch to the teaching
    # profile + expansion so every step is explained rather than trimmed.
    _typed_len = len(markdown_doc.markdown or "")
    if (markdown_doc.converter == "typed"
            and _typed_len < 2000
            and config.text_density == DEFAULT_DENSITY
            and config.content_mode == "compress"):
        config = replace(config, text_density="teaching", content_mode="expand")
        logger.info(
            "short typed input (%d chars) — using 'teaching' density + expansion pass",
            _typed_len,
        )

    result = PipelineResult(
        source_name=deck_title(markdown_doc.source_name, markdown_doc.markdown),
        markdown=markdown_doc.markdown,
        converter=markdown_doc.converter,
    )
    runner = _StageRunner(result, progress)
    started = time.time()

    # 1. Markdown → semantic sections (heading boundaries, not word windows)
    sections: List[dict] = []

    def _convert():
        nonlocal sections
        sections = split_sections(markdown_doc.markdown, max_level=2)
        result.parsed_units = sections_to_parsed_dicts(sections)

        # A scanned PDF extracts to almost nothing — page headers and little
        # else. Every downstream stage then runs happily on empty input and the
        # deck comes out with one slide reading "Page 1", which looks like a
        # bug in the renderer rather than a document that needs OCR. Say so.
        #
        # Typed input is exempt: a short outline is the user's own words and
        # however brief it is, it is deliberate — there is no failed extraction
        # to warn about.
        if markdown_doc.converter != "typed":
            body = " ".join(str(u.get("text") or "") for u in result.parsed_units)
            body = re.sub(r"(?i)\bpage\s*\d+\b", "", body).strip()
            if len(body) < _MIN_EXTRACTED_CHARS:
                has_images = bool(getattr(markdown_doc, "assets", None))
                raise ValueError(
                    f"Only {len(body)} characters of text could be extracted "
                    f"from {markdown_doc.source_name!r}. "
                    + (
                        "The document appears to be scanned or image-only, so "
                        "it needs OCR: set GEMINI_API_KEY and enable vision OCR."
                        if has_images
                        else "The document appears to be empty or unreadable."
                    )
                )
        return len(result.parsed_units)

    runner.run("convert", _convert, critical=True)

    # 2. Sections → chunks, with images anchored to the section that discusses
    #    them rather than to whichever one shares their list position.
    def _chunk():
        attached = attach_assets_to_units(
            result.parsed_units, sections, markdown_doc.assets
        )
        if attached:
            logger.info("anchored %d image(s) to their matching sections", attached)
        # One section becomes one slide; the density stage decides how much
        # fits and paginates the rest. Without this, a 22-paragraph section
        # produced 22 near-empty slides sharing one title.
        meta = markdown_doc.meta or {}
        if meta.get("slide_pages"):
            from learnova.pipeline.slide_chunks import chunks_from_pages, md_fingerprint

            if meta.get("md_sha") == md_fingerprint(markdown_doc.markdown):        # unedited: use the structured pages
                result.chunks = chunks_from_pages(meta["slide_pages"])
                logger.info("slide deck: %d slides kept page by page", len(result.chunks))
                return len(result.chunks)
        if meta.get("notebook"):                     # one notebook step per slide, code kept line by line
            result.chunks = []
            for i, u in enumerate(result.parsed_units):
                ch = {"id": i, "title": u.get("title") or "Notebook", "text": u.get("text") or "", "source": "notebook"}
                for key in ("image", "images"):
                    if u.get(key):
                        ch[key] = u[key]
                result.chunks.append(ch)
            logger.info("notebook: %d steps kept cell by cell", len(result.chunks))
            return len(result.chunks)
        merged = merge_chunks_by_section(chunk_parsed_data(result.parsed_units))

        # A section that enumerates phases / methods / types where each item has
        # its own explanation teaches best as: one "overview" slide (the item
        # names, animated in one by one) + one slide per item. Explode those.
        from learnova.ai.enumeration import split_into_item_sections

        exploded: list = []
        for ch in merged:
            parts = split_into_item_sections(ch.get("text") or "", ch.get("title") or "")
            if not parts:
                exploded.append(ch)
                continue
            logger.info("split %r into overview + %d item slide(s)",
                        ch.get("title"), len(parts) - 1)
            for p in parts:
                child = dict(ch)
                child["title"] = p["title"]
                child["text"] = p["text"]
                child["enum_item"] = {
                    "index": p["index"], "total": p["total"],
                    "kind": p["kind"], "overview": p.get("overview", False),
                    "items": p.get("items"),
                }
                # The section's figure stays with the overview slide only.
                if not p.get("overview"):
                    child.pop("image", None)
                exploded.append(child)

        for i, ch in enumerate(exploded):
            ch["id"] = i
        result.chunks = exploded
        return len(result.chunks)

    runner.run("chunk", _chunk, critical=True)

    # 3. Vision OCR over unique images
    def _vision():
        from learnova.ai.image_describer import describe_images

        pending, seen = [], set()
        for i, chunk in enumerate(result.chunks):
            image = chunk.get("image")
            if not image or not image.get("bytes"):
                continue
            key = hashlib.sha256(image["bytes"]).hexdigest()[:16]
            if key in seen:
                continue
            seen.add(key)
            pending.append({"index": i, "bytes": image["bytes"],
                            "ext": image.get("ext", "png")})
        if not pending:
            return 0

        described = describe_images(pending)
        by_bytes = {d["bytes"]: d["description"]
                    for d in described if "bytes" in d and "description" in d}
        for chunk in result.chunks:
            image = chunk.get("image")
            if not image:
                continue
            description = by_bytes.get(image.get("bytes"))
            if description:
                # Strip any nested marker the describer added; keep just the text.
                clean = re.sub(r"^\s*\[[^\n\]]*:?\s*|\s*\]\s*$", "", str(description)).strip()
                from learnova.textutils import is_readable

                if not is_readable(clean):
                    continue                                   # misread ticks and equations: no caption, no hint
                image["description"] = clean
                # Kept beside the slide, never inside its text: OCR of a figure is a hint for choosing the visual, and
                # every path that bulletises chunk text would otherwise turn axis labels and equation scraps into points.
                chunk.setdefault("figure_text", clean)
        return len(by_bytes)

    has_images = any(
        c.get("image") and c["image"].get("bytes") for c in result.chunks
    )
    runner.run(
        "vision_ocr", _vision,
        skip=not (config.enable_vision_ocr and has_images),
        skip_reason="no images" if not has_images else "disabled",
    )

    # 4. Keyword context store. Not queried by the main path, so failure is
    #    harmless — it exists for future retrieval-augmented stages.
    def _index():
        from learnova.rag.retriever import ChunkRetriever

        store = ChunkRetriever(result.chunks)
        count = len(store.get_all_chunks())
        del store
        return count

    runner.run("index", _index)

    # 5. Layout classification (LLM, with heuristic fallback inside)
    def _layout():
        if config.content_mode == "preserve":
            # No summarising. Keep the whole text, then plan each slide's size (split long, flag short),
            # recover tables, and add student aids (key terms from the document's own definitions, prompts, glossary).
            from learnova.pipeline.enrich import enrich_deck as _enrich_deck
            from learnova.pipeline.planner import plan_to_budget, preserve_chunks
            from learnova.pipeline.table_pages import paginate_tables

            result.improved = preserve_chunks(result.chunks)
            paginate_tables(result.improved)
            _cap = {"compact": 170, "balanced": 130, "detailed": 95}.get(config.slide_detail, 130)
            _pages = int((markdown_doc.meta or {}).get("pages") or 0) if not (markdown_doc.meta or {}).get("slide_pages") else 0   # a slide deck keeps its own length
            # a report's length sets the deck's length: ~1 / 1.5 / 2.2 slides per source page for compact / balanced / detailed
            _target = round(_pages * {"compact": 1.0, "balanced": 1.5, "detailed": 2.2}.get(config.slide_detail, 1.5)) if _pages >= 4 else None
            plan_to_budget(result.improved, _cap, _target)
            from learnova.pipeline.enrich import mark_source_agenda

            mark_source_agenda(result.improved)
            from learnova.pipeline.enrich import mark_source_outcomes

            mark_source_outcomes(result.improved)
            stats = _enrich_deck(result.improved)
            from learnova.pipeline.polish import polish_deck

            stats.update(polish_deck(result.improved))
            try:
                from learnova.ai import assist

                if assist.llm_available():
                    # With a working key: assertion titles, plain-words explanations for thin slides, examples and key terms.
                    # Anything the AI cannot do (quota, bad answer) keeps the rule-based version.
                    todo = []
                    for i, e in enumerate(result.improved):
                        imp = e.get("improved") or {}
                        orig = e.get("original") or {}
                        if (str(imp.get("layout_type", "")).upper() == "QUIZ" or imp.get("is_agenda") or imp.get("is_outcomes") or imp.get("is_summary") or imp.get("is_glossary")
                                or imp.get("is_activity") or orig.get("slide_kind") in {"title", "section"} or "[TABLE DATA]" in str(orig.get("text") or "")):
                            continue
                        text = " ".join(map(str, imp.get("bullets") or [])) or str(orig.get("text") or "")
                        from learnova.ai.escalation import polish_needed, should_escalate

                        if len(text.split()) >= 4 and should_escalate("titles", polish_needed(str(imp.get("title") or ""), text)):
                            todo.append({"id": i, "title": str(imp.get("title") or ""), "text": text})
                    for sid, extra in assist.ai_polish(todo).items():
                        imp = result.improved[sid]["improved"]
                        if extra.get("title"):
                            imp["source_title"] = imp.get("title")
                            imp["title"] = extra["title"]
                        if extra.get("explain"):
                            imp["explain"] = extra["explain"]
                        if extra.get("example"):
                            imp["example"] = extra["example"]
                        for t in extra.get("terms", []):
                            imp.setdefault("key_terms", []).append(t)
                    # A thin slide carries its explanation and example in the body as real points, not as small print.
                    for e in result.improved:
                        imp = e.get("improved") or {}
                        body = [str(b) for b in (imp.get("bullets") or [])]
                        # only a really thin slide, and only sentences that say something the points do not: on a
                        # 45-word slide they restated its facts ("Wi-Fi 4, 5 and 6 offer 600, 3,500 …") as extra cards
                        if (imp.get("explain") and len(" ".join(body).split()) < 20 and str(imp.get("layout_type", "")).upper() != "QUIZ"
                                and _plain_prose(imp, body)):
                            have = set(re.findall(r"[a-z0-9]{3,}", " ".join(body).lower()))
                            sents = [x.strip() for x in re.split(r"(?<=[.!?])\s+", str(imp["explain"])) if len(x.split()) >= 4]
                            sents = [x for x in sents if (lambda w: w and sum(1 for t in w if t in have) / len(w) < 0.5)(re.findall(r"[a-z0-9]{3,}", x.lower()))]
                            if sents:
                                imp.pop("explain")
                                imp["bullets"] = body + sents[:3] + ([f"Example: {imp.pop('example')}"] if imp.get("example") else [])
                    stats["ai_polished"] = sum(1 for e in result.improved if (e.get("improved") or {}).get("source_title"))
            except Exception:
                logger.exception("LLM enrichment failed")
            logger.info("preserve mode: %d slides, %s", len(result.improved), stats)
            return len(result.improved)
        result.improved = improve_chunks(result.chunks)

        # Carry the enumeration-split metadata onto the improved slide, and turn
        # an "overview" slide into an animated step list of the item names —
        # each item reveals on its own click ("showing", explanation comes on
        # the per-item slides that follow).
        for entry in result.improved:
            ei = (entry.get("original") or {}).get("enum_item")
            if not ei:
                continue
            imp = entry.get("improved") or {}
            imp["enum_item"] = ei
            # Keep the "Stage 2 of 5: …" title the split assigned — the LLM
            # tends to rename it to just the concept and lose the step context.
            chunk_title = str((entry.get("original") or {}).get("title") or "").strip()
            if chunk_title and re.match(r"^[A-Za-z]+\s+\d+\s+of\s+\d+", chunk_title):
                imp["title"] = chunk_title
            if ei.get("overview") and ei.get("items"):
                items = [str(x) for x in ei["items"] if str(x).strip()]
                imp["layout_type"] = "FLOWCHART"
                imp["bullets"] = items
                imp["flow_steps"] = items
                imp["force_build"] = True          # animate even in flat view
                imp.setdefault("takeaway",
                               f"The {len(items)} {ei.get('kind', 'parts')}, in order.")
            entry["improved"] = imp
        # A takeaway that repeats verbatim across slides (a filler line, or the
        # same sentence the heuristic lifted twice) is noise — keep the first,
        # blank the rest. Also drop a takeaway that just restates a bullet.
        seen_tk: set = set()
        for entry in result.improved:
            imp = entry.get("improved") or {}
            tk = re.sub(r"\s+", " ", str(imp.get("takeaway", ""))).strip()
            if not tk:
                continue
            norm = re.sub(r"[^a-z0-9 ]", "", tk.lower())
            bullets_norm = " ".join(
                re.sub(r"[^a-z0-9 ]", "", str(b).lower()) for b in (imp.get("bullets") or [])
            )
            if norm in seen_tk or (len(norm) > 15 and norm in bullets_norm):
                imp["takeaway"] = ""
            else:
                seen_tk.add(norm)

        # Consecutive slides the LLM gave the *same* title (it splits a sparse
        # title/intro page into 2-3 chunks and labels each one "Unit 1: ...").
        # Fold them into the first so the deck opens with one clean slide.
        def _tnorm(s: str) -> str:
            return re.sub(r"[^a-z0-9 ]", "", re.sub(r"\s+", " ", str(s).lower())).strip()

        def _same_topic(a: str, b: str) -> bool:
            # Exact after normalisation, or a near-identical reword (the LLM
            # renames "What is NLP?" and "Introduction to NLP" both to
            # "Introduction to Natural Language Processing").
            na, nb = _tnorm(a), _tnorm(b)
            if not na or not nb:
                return False
            if na == nb:
                return True
            wa, wb = set(na.split()), set(nb.split())
            long = wa if len(wa) >= len(wb) else wb
            return len(wa & wb) >= 0.9 * len(long) and len(long) >= 3

        merged: list = []
        for entry in result.improved:
            imp = entry.get("improved") or {}
            if merged:
                prev = merged[-1].get("improved") or {}
                if _same_topic(prev.get("title"), imp.get("title")):
                    pb = list(prev.get("bullets") or [])
                    seen_b = {_tnorm(b) for b in pb}
                    for b in imp.get("bullets") or []:
                        if _tnorm(b) not in seen_b:
                            pb.append(b)
                            seen_b.add(_tnorm(b))
                    prev["bullets"] = pb
                    if not str(prev.get("takeaway", "")).strip():
                        prev["takeaway"] = imp.get("takeaway", "")
                    continue
            merged.append(entry)
        result.improved = merged
        return len(result.improved)

    runner.run("layout", _layout, critical=True)

    # 6. Deterministic visual planning. Detects real flowcharts, comparison
    #    tables and KPI callouts from the text itself — the only source of
    #    visual structure when the input is a typed syllabus with no images.
    def _visual_plan():
        return enrich_deck(result.improved)

    _preserve = config.content_mode == "preserve"
    runner.run(
        "visual_plan", _visual_plan,
        skip=(not config.enable_visual_planner) or _preserve, skip_reason="superseded by the content engine" if _preserve else "disabled",
    )

    # 6a. Visual data — for slides whose chosen visual needs structured data
    #     (a chart, a 2x2 matrix, a comparison table, a mind map, a dated
    #     timeline) that the regex extractor could not pull, ask the LLM for it
    #     once. Attaches ``improved["visual_data"]`` for the deck director.
    #     Bounded, rate-limit-aware, and a no-op without a provider.
    _visual_data_on = os.getenv("LEARNOVA_VISUAL_DATA_LLM", "1").lower() in {"1", "true", "yes", "on"}

    def _visual_data():
        from learnova.pipeline.visual_data_stage import fill_visual_data

        return f"{fill_visual_data(result.improved)} slide(s) enriched"

    runner.run(
        "visual_data", _visual_data,
        skip=not _visual_data_on,
        skip_reason="LEARNOVA_VISUAL_DATA_LLM=0",
    )

    # 6b. Expansion pass — turn terse bullets into full teaching sentences that
    #     keep the reasoning. Only for lessons meant to be taught (content_mode
    #     "expand" or the "teaching" density). LLM-backed; degrades to a no-op.
    _do_expand = (
        config.content_mode == "expand"
        or str(config.text_density).lower() == "teaching"
    ) and config.content_mode != "preserve"

    def _expand():
        from learnova.pipeline.expander import expand_deck

        n = expand_deck(
            result.improved,
            density=config.text_density,
            content_mode=config.content_mode,
        )
        return f"{n} slide(s) expanded"

    runner.run(
        "expand", _expand,
        skip=not _do_expand,
        skip_reason="not a teaching build (content_mode!='expand', density!='teaching')",
    )

    # 7. Pedagogical enhancement — examples, analogies, revision points.
    #    Optional and LLM-backed; an empty result just means plainer slides.
    profile = get_profile(config.text_density)
    enhanced_by_index: Dict[int, Any] = {}

    def _enhance():
        nonlocal enhanced_by_index
        enhanced_by_index = enhance_deck(result.improved, density=config.text_density)
        return len(enhanced_by_index)

    runner.run(
        "enhance", _enhance,
        skip=_preserve or not (config.enable_enhancement and profile.include_enhancement),
        skip_reason=("handled by the planner's enrichment" if _preserve else "disabled" if not config.enable_enhancement
                     else f"density '{profile.id}' omits enrichment"),
    )

    # 8. Apply the density budget and paginate overflow onto continuation
    #    slides, so nothing is truncated.
    def _density():
        before = len(result.improved)
        result.improved = apply_density(
            result.improved, config.text_density, enhanced_by_index
        )
        result.density_profile = profile.id

        # Guarantee a takeaway on every content slide. The presenter view and
        # the engagement score both rely on it, and neither the LLM nor the
        # extractive path fills it reliably (continuation slides especially).
        from learnova.ai.extractive import split_sentences
        from learnova.textutils import clean_bullet

        for entry in result.improved:
            imp = entry.get("improved") or {}
            if str(imp.get("takeaway", "")).strip():
                continue
            bl = [str(b) for b in (imp.get("bullets") or []) if str(b).strip()]
            if len(bl) < 2:
                continue
            # A takeaway is the slide's "so what" — a full statement, not a bare
            # label. Prefer a mid-length sentence that actually asserts
            # something (has a verb), scanning from the top of the slide.
            def _verby(s: str) -> bool:
                return bool(re.search(
                    r"\b(is|are|was|were|has|have|involves?|enables?|allows?|"
                    r"provides?|helps?|uses?|refers?|means|consists?|converts?|"
                    r"focuses?|deals?|works?|represents?|makes?|requires?)\b",
                    s, re.I))
            cand = next(
                (b for b in bl if 8 <= len(b.split()) <= 28 and _verby(b)), "")
            if not cand:
                sents = split_sentences(" ".join(bl))
                cand = next(
                    (s for s in sents if 8 <= len(s.split()) <= 26 and _verby(s)), "")
            cand = clean_bullet(cand).rstrip(".")
            if cand:
                imp["takeaway"] = cand[:1].upper() + cand[1:]
        return f"{before} -> {len(result.improved)} slides"

    runner.run("density", _density, skip=_preserve, skip_reason="preserve mode keeps every word; the planner splits instead")

    # Long tables become continuation slides (header repeated) before checkpoints are placed.
    try:
        from learnova.pipeline.polish import name_parts
        from learnova.pipeline.table_pages import paginate_tables

        if not _preserve:                                  # preserve mode split its tables before the polish pass
            _added = paginate_tables(result.improved)
            if _added:
                logger.info("table pagination: +%d continuation slide(s)", _added)
        name_parts(result.improved)                        # parts are named, never "(2/5)" / "(continued)"
    except Exception:
        logger.exception("table pagination failed")

    # 9. Quiz generation + interleaving
    def _quiz():
        # a checkpoint every 3–4 content slides keeps students active; only very long decks space them out (at most 20 checkpoints)
        _freq = max(config.quiz_frequency, -(-len(result.improved) // 20))
        result.quizzes = generate_quizzes(result.improved, frequency=_freq, positions=config.quiz_positions or None)
        result.final_deck = interleave_quizzes_into_slides(
            result.improved, result.quizzes,
            frequency=_freq,
            inline=(config.quiz_style != "slide"),
            positions=config.quiz_positions or None,
        )
        return len(result.final_deck)

    if config.enable_quizzes:
        runner.run("quiz", _quiz)
    else:
        runner.run("quiz", _quiz, skip=True, skip_reason="disabled")

    # A quiz failure must not cost us the deck.
    if not result.final_deck:
        result.final_deck = list(result.improved)

    # 6b''. One batched request for sharper takeaways (no-op without a provider)
    def _takeaways():
        from learnova.ai import assist

        items = []
        for i, e in enumerate(result.final_deck):
            imp = e.get("improved") if isinstance(e.get("improved"), dict) else None
            if imp and str(imp.get("layout_type", "")).upper() != "QUIZ":
                body = " ".join(str(b) for b in (imp.get("bullets") or [])) or str((e.get("original") or {}).get("text") or "")
                from learnova.ai.escalation import should_escalate, title_is_weak

                # a title that already states the point gives a good rule-based takeaway: no model call for it
                if should_escalate("takeaway", title_is_weak(str(imp.get("title") or ""))):
                    items.append({"id": i, "title": str(imp.get("title") or ""), "text": body})
        got = assist.polish_takeaways(items)
        for i, t in got.items():
            result.final_deck[i]["improved"]["takeaway_llm"] = t
        return f"{len(got)} takeaway(s)"

    try:
        _takeaways()
    except Exception:
        logger.exception("takeaway polish failed")

    # 6c. Illustrations — only where the policy says an image adds meaning.
    def _illustrate():
        from learnova.ai.image_gen import illustrate_deck
        from learnova.rendering.theme_engine import resolve_theme

        theme = resolve_theme(result.source_name, config.theme_id, config.theme_spec)
        n_ill = illustrate_deck(result.final_deck, theme, config.image_mode)
        from learnova.ai.escalation import mode, summary

        logger.info("AI escalation (%s): %s", mode(), summary() or "no model calls needed")
        return f"{n_ill} illustration(s)"

    runner.run("illustrate", _illustrate, skip=(not config.enable_illustrations) or config.image_mode == "off", skip_reason="disabled")

    # 6d. Interactive labs for the deck's topics, generated in parallel (AI-written with a key) so the builders find them ready.
    def _labs():
        from learnova.labs import prefetch

        return f"{prefetch(result.final_deck)} lab(s)"

    try:
        runner.run("labs", _labs)
    except Exception:
        logger.exception("lab prefetch failed")

    # 7. Engagement scoring
    def _score():
        result.scores = score_all_slides(result.final_deck)
        return result.scores.get("overall_score", 0)

    if runner.run("score", _score) is None:
        result.scores = {"slide_scores": [], "overall_score": 0}

    # the converted deck's own subtitle ("By Tina D'abreo") rides along in the deck for the title slide
    _sub = (getattr(markdown_doc, "meta", None) or {}).get("deck_subtitle")
    if _sub and result.final_deck:
        result.final_deck[0].setdefault("deck_meta", {})["subtitle"] = str(_sub)[:120]

    # 11/12. Artifact rendering, each in an isolated interpreter
    def _pptx():
        result.pptx_bytes = build_pptx_safe(
            result.final_deck, topic_title=result.source_name,
            theme_id=config.theme_id, theme_spec=config.theme_spec,
        )
        return len(result.pptx_bytes or b"")

    runner.run("build_pptx", _pptx, skip=not config.build_pptx, skip_reason="disabled")

    def _html():
        result.html_bytes = build_html_safe(
            result.final_deck, topic_title=result.source_name,
            theme_id=config.theme_id, theme_spec=config.theme_spec,
        )
        return len(result.html_bytes or b"")

    runner.run("build_html", _html, skip=not config.build_html, skip_reason="disabled")

    result.total_seconds = time.time() - started
    logger.info("[pipeline] COMPLETE — total=%.1fs", result.total_seconds)
    return result


def run_all(
    path: str,
    source_name: Optional[str] = None,
    config: Optional[PipelineConfig] = None,
    progress: Optional[ProgressFn] = None,
) -> PipelineResult:
    """Convenience wrapper: convert then generate, with no review step."""
    config = config or PipelineConfig()
    markdown_doc = build_markdown(path, source_name=source_name, config=config)
    return generate(markdown_doc, config=config, progress=progress)


__all__ = [
    "PipelineConfig",
    "PipelineResult",
    "StageEvent",
    "STAGES",
    "build_markdown",
    "generate",
    "run_all",
]
