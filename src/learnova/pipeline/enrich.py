"""
Student-oriented enrichment — adds understanding without removing or inventing content.

* **Glossary** — terms the document itself defines ("X is …", "X refers to …", "Machine Learning (ML)") are
  collected across the whole deck. Every slide that *uses* a term defined elsewhere gets a "Key terms" strip with
  that definition, so a student never meets an unexplained word. A Glossary slide closes the deck.
* **Discussion prompt** — a "think about it" question chosen from the slide's visual (a process asks which step
  matters most, a comparison asks when you would pick each side…), shown in speaker notes and the web deck.
* **Optional LLM enrichment** (``ai/assist.enrich_slides``) — a worked example and extra term definitions for
  short slides, in one batched request. Nothing here needs a model.
"""

from __future__ import annotations

import re
from typing import Dict, List, Tuple

from learnova.visuals.engine import decide, split_sentences

_DEF = [
    re.compile(r"^(?:The\s+)?([A-Z][\w\-/]*(?:\s+[\w\-/]+){0,3}?)\s+(?:is|are)\s+(?:a|an|the)\s+(.{14,170}?)[.;]?$"),
    re.compile(r"^(?:The\s+)?([A-Za-z][\w\-/]*(?:\s+[\w\-/]+){0,3}?)\s+(?:refers to|means|denotes|is defined as|is known as|is called|stands for)\s+(.{8,170}?)[.;]?$"),
]
_ACR = re.compile(r"\b([A-Z][A-Za-z\-]+(?:\s+[A-Za-z\-]+){1,4})\s+\(([A-Z]{2,8}s?)\)")
_BAD_START = {"this", "it", "there", "they", "these", "those", "we", "you", "he", "she", "that", "which", "what", "one"}


def _clip(text: str, n: int = 20) -> str:
    w = text.split()
    return " ".join(w[:n]).rstrip(",;:") + ("…" if len(w) > n else "")


def build_glossary(entries: List[dict]) -> Dict[str, Tuple[str, int]]:
    """term(lower) → (definition, slide index where it is defined)."""
    gl: Dict[str, Tuple[str, int]] = {}
    for i, e in enumerate(entries):
        imp = e.get("improved") or {}
        if str(imp.get("layout_type", "")).upper() == "QUIZ" or imp.get("is_overview"):
            continue
        text = str((e.get("original") or {}).get("text") or "")
        if "[TABLE DATA]" in text:
            continue
        for s in split_sentences(text):
            for rx in _DEF:
                m = rx.match(s.strip())
                if m:
                    term, d = m.group(1).strip(), m.group(2).strip()
                    if term.split()[0].lower() in _BAD_START or len(term) < 3 or len(term.split()) > 4:
                        continue
                    gl.setdefault(term.lower(), (f"{term}: " and _clip(d), i))
                    break
            for m in _ACR.finditer(s):
                gl.setdefault(m.group(2).lower(), (f"{m.group(1)}", i))
        if len(gl) >= 80:
            break
    return gl


def attach_key_terms(entries: List[dict], gl: Dict[str, Tuple[str, int]], per_slide: int = 2, regap: int = 12) -> int:
    """
    A term is explained where a student first meets it after its definition, then only again after ``regap`` slides —
    and a term that runs through most of the deck (its central topic) is explained once, not on every slide.
    """
    texts = [str((e.get("original") or {}).get("text") or "") for e in entries]
    n_slides = max(1, len(entries))
    freq = {t: sum(1 for x in texts if re.search(rf"(?<![\w]){re.escape(t)}(?![\w])", x, re.I)) for t in gl}
    last_shown: Dict[str, int] = {}
    n = 0
    for i, e in enumerate(entries):
        imp = e.get("improved") or {}
        if str(imp.get("layout_type", "")).upper() == "QUIZ" or imp.get("is_glossary"):
            continue
        text = texts[i]
        if "[TABLE DATA]" in text:
            continue
        hits = []
        for term, (d, src) in gl.items():
            if src == i:  # the slide that defines it already explains it
                continue
            central = freq.get(term, 0) > 0.3 * n_slides and n_slides >= 10
            if term in last_shown and (central or i - last_shown[term] < regap):
                continue
            if re.search(rf"(?<![\w]){re.escape(term)}(?![\w])", text, re.I):
                hits.append((len(term), term, d))
        hits.sort(reverse=True)
        chosen = hits[:per_slide]
        kt = [{"term": t if t.isupper() or len(t) < 4 else t[:1].upper() + t[1:], "definition": d} for _, t, d in chosen]
        for _, t, _ in chosen:
            last_shown[t] = i
        if kt:
            imp["key_terms"] = kt
            n += 1
    return n


def glossary_slides(entries: List[dict], gl: Dict[str, Tuple[str, int]], per_slide: int = 6, minimum: int = 4, max_terms: int = 12) -> int:
    import re as _re

    if any(_re.search(r"key terms|glossary|terminology|vocabulary|key concepts|definitions", str((e.get("improved") or {}).get("title", "")), _re.I) for e in entries):
        return 0               # the source already has its own glossary section; a second one would only repeat it
    corpus = " ".join(str((e.get("original") or {}).get("text") or "") for e in entries).lower()
    ranked = sorted(((corpus.count(t), t, d) for t, (d, _) in gl.items() if len(d.split()) >= 3), reverse=True)
    items = [(t, d) for _, t, d in ranked[:max_terms]]
    if len(items) < minimum:
        return 0
    base = entries[0] if entries else None
    if base is None:
        return 0
    import copy

    pages = [items[i:i + per_slide] for i in range(0, len(items), per_slide)]
    added = 0
    for k, page in enumerate(pages, 1):
        e = copy.deepcopy(base)
        lines = [f"{(t[:1].upper() + t[1:]) if len(t) < 30 else t[:30]}: {d}" for t, d in page]
        e["original"] = {**(e.get("original") or {}), "text": "\n".join(lines), "title": "Glossary"}
        e.get("original", {}).pop("image", None)
        e["improved"] = {"layout_type": "MINIMAL_TEXT", "title": "Glossary" if len(pages) == 1 else f"Glossary ({k}/{len(pages)})",
                         "bullets": lines, "takeaway": "", "verbatim": [], "is_glossary": True}
        entries.append(e)
        added += 1
    return added


_THINK = {
    "PROCESS_LINEAR": "Which step would break the whole process if it failed — and why?",
    "PROCESS_CYCLIC": "What would happen if the cycle stopped after the second step?",
    "TIMELINE": "Which of these events changed things the most, and why?",
    "COMPARE_TABLE": "In what situation would you choose one side over the other?",
    "COMPARE_VISUAL": "Do the advantages outweigh the trade-offs? Argue both sides.",
    "MATRIX_GRID": "Place a real example of your own in each quadrant.",
    "LAYERS": "How does each level depend on the one beneath it?",
    "FUNNEL": "Where do you lose the most — and what could you change there?",
    "STAT_TILES": "What might explain these numbers?",
    "DEFINITION": "Give one real-life example of this idea.",
    "FORMULA_CALLOUT": "What happens to the result if one of the inputs doubles?",
    "CAUSE_EFFECT": "Where could you break this chain of events?",
    "CHECKLIST": "Which of these would you do first, and why?",
    "SET_DIAGRAM": "Name one more thing that belongs in the overlap.",
    "REFERENCES": "",
    "FLOWCHART": "Trace the flowchart with an input of your own: which branch do you take at each decision, and why?",
    "ALGORITHM": "Dry-run the algorithm on a tiny example: what changes after the first pass through the loop?",
    "STEPPER": "Change one number in the problem: which steps change, and which stay the same?",
    "WORKED_EXAMPLE": "Change one number in the problem: which steps change, and which stay the same?",
    "KEY_POINTS": "Which of these points would you explain first to a friend, and how?",
    "PROSE": "Summarise the idea of {topic} in one sentence, then give an example from real life.",
    "DEFINITION": "Give one real-life example of {topic}, and one thing that is not an example.",
}


def attach_prompts(entries: List[dict]) -> int:
    n = seen = 0
    for e in entries:
        imp = e.get("improved") or {}
        if str(imp.get("layout_type", "")).upper() == "QUIZ" or imp.get("is_glossary"):
            continue
        text = str((e.get("original") or {}).get("text") or "")
        try:
            fam = decide(str(imp.get("title", "")), text, [str(b) for b in (imp.get("bullets") or [])]).family
        except Exception:
            fam = ""
        q = _THINK.get(fam, "Explain {topic} in your own words, in one sentence.") if fam != "REFERENCES" else ""
        topic = re.sub(r"\s*\((?:\d+\s*/\s*\d+|continued)\).*$", "", str(imp.get("source_title") or imp.get("title") or "this idea")).strip()
        topic = topic if len(topic.split()) <= 7 else "this idea"
        if q:
            imp["think"] = q.replace("{topic}", topic[:1].lower() + topic[1:] if topic != topic.upper() else topic)
            n += 1
            seen += 1
            # every third content slide shows its question to the class (between the checkpoint quizzes); the rest stay in the notes
            if seen % 3 == 0 and not imp.get("is_agenda") and not imp.get("is_summary"):
                imp["think_visible"] = True
    return n


def _lead(entry: dict, max_words: int = 20) -> str:
    imp = entry.get("improved") or {}
    first = next((str(b).strip() for b in (imp.get("bullets") or []) if str(b).strip() and not str(b).startswith("###")), "")
    step = re.compile(r"^(?:step\s*\d|\d+[.)]\s|for\s+\w+\s+in\b|def\s|if\s.*:)", re.I)
    if step.match(first):                           # "Step 1 : set MIN to location 0" says nothing on its own
        first = str(imp.get("takeaway") or "").strip() or next(
            (str(b).strip() for b in imp.get("bullets") or [] if str(b).strip() and not step.match(str(b).strip())
             and not str(b).startswith("###")), "")
    first = re.sub(r"^(?:first(?:ly)?|second(?:ly)?|next|then|finally|however|also)\b[,:]?\s*", "", first, flags=re.I)
    words = first.split()
    if len(words) > max_words:
        cut = " ".join(words[:max_words])
        m = re.search(r".*[.;:]", cut)
        if m and len(m.group(0).split()) >= 6:
            first = m.group(0)
        else:
            from learnova.pipeline.polish import _first_claim

            first = _first_claim({"bullets": [first]}) or cut.rstrip(",;: ") + "…"
    return first


def summary_slide(entries: List[dict], minimum_slides: int = 3, max_items: int = 7, minimum_picks: int = 3) -> int:
    """A closing "Key takeaways" slide: one line per section, taken from the deck's own text (nothing invented)."""
    import copy

    skip = lambda imp: (str(imp.get("layout_type", "")).upper() == "QUIZ" or imp.get("is_glossary") or imp.get("is_overview") or imp.get("is_summary") or imp.get("is_activity") or imp.get("is_agenda") or imp.get("is_outcomes"))  # noqa: E731
    content = [e for e in entries if not skip(e.get("improved") or {})]
    if len(content) < minimum_slides:
        return 0
    own = re.compile(r"^\s*(?:summary|conclusions?|recap|key (?:takeaways|points)|wrap[- ]?up|in summary)\b", re.I)
    if any(own.search(str((e.get("original") or {}).get("title") or (e.get("improved") or {}).get("source_title") or ""))
           for e in content[-3:]):
        return 0                                     # the teacher already closes with a summary: a second one repeats it
    seen, picks = set(), []
    for e in content:
        imp = e.get("improved") or {}
        key = str(imp.get("section") or imp.get("title") or "")
        if key in seen:
            continue
        seen.add(key)
        lead = _lead(e)
        title = re.sub(r"\s*\((?:\d+\s*/\s*\d+|continued)\).*$", "", str(imp.get("title") or key)).strip()   # "Homonymy (2/2): S" -> "Homonymy"
        if lead and title:
            from learnova.pipeline.polish import _GENERIC, _clean_title

            title = re.sub(r"^(?:algorithm|definition|example|steps?)\s+of\s+", "", _clean_title(title), flags=re.I)
            if _GENERIC.match(title):                # "INTRODUCTION: Sorting is …" -> "Sorting: …"
                m = re.match(r"^([A-Z][\w-]*(?:\s+[\w-]+){0,2}?)\s+(?:is|are|means|refers)\b", lead)
                if not m:
                    continue
                title = m.group(1)
            picks.append((title[:1].upper() + title[1:], lead))
    if len(picks) < minimum_picks:
        return 0
    if len(picks) > max_items:                       # even sample across the deck
        step = len(picks) / max_items
        picks = [picks[int(i * step)] for i in range(max_items)]
    base = copy.deepcopy(content[0])
    lines = [f"{_label(t, 38)}: {l}" for t, l in picks]       # never "Sorting is used in datab: …"
    base["original"] = {**(base.get("original") or {}), "text": "\n".join(lines), "title": "Key takeaways"}
    base["original"].pop("image", None)
    base["improved"] = {"layout_type": "MINIMAL_TEXT", "title": "Key takeaways", "bullets": lines, "takeaway": "", "verbatim": [],
                        "is_summary": True}
    entries.append(base)
    return 1


def activity_slide(entries: List[dict], gl: Dict[str, Tuple[str, int]], pairs: int = 5) -> int:
    """An interactive "Match the terms" slide from the deck's own definitions (web deck: click a term, then its meaning)."""
    import copy

    if any((e.get("improved") or {}).get("is_activity") for e in entries):
        return 0
    corpus = " ".join(str((e.get("original") or {}).get("text") or "") for e in entries).lower()
    cands = []
    for term, (definition, _) in gl.items():
        words = len(definition.split())
        if 3 <= len(term.split()) + 0 <= 3 or len(term) <= 28:
            if 4 <= words <= 18:
                cands.append((corpus.count(term), term, definition))
    cands.sort(reverse=True)
    chosen = cands[:pairs]
    if len(chosen) < 4 or not entries:
        return 0
    base = copy.deepcopy(entries[0])
    lines = [f"{t[:1].upper() + t[1:]}: {d}" for _, t, d in chosen]
    base["original"] = {**(base.get("original") or {}), "text": "\n".join(lines), "title": "Match the terms"}
    base["original"].pop("image", None)
    base["improved"] = {"layout_type": "MINIMAL_TEXT", "title": "Match the terms", "bullets": lines, "takeaway": "", "verbatim": [], "is_activity": True,
                        "activity": {"kind": "match", "pairs": [{"term": t[:1].upper() + t[1:], "definition": d} for _, t, d in chosen]}}
    entries.append(base)
    return 1


def _label(t: str, n: int = 44) -> str:
    """An agenda label of at most ``n`` characters that never ends mid-word: a long "Topic: subtitle" keeps its topic,
    anything else is cut at the last whole word ("…method for word-s" was the old cut)."""
    t = t.strip()
    if len(t) <= n:
        return t
    head = t.split(":", 1)[0].strip()
    if ":" in t and 2 <= len(head) <= n:
        return head
    cut = t[:n + 1].rsplit(" ", 1)[0].rstrip(",;:–—-")
    return (cut if cut else t[:n]) + "…"


def agenda_slide(entries: List[dict], minimum_sections: int = 4, max_items: int = 8) -> int:
    """An opening "Agenda" roadmap: the deck's own section titles, in order."""
    import copy

    if any(re.match(r"^\s*(?:content|contents|agenda|outline|syllabus|topics|table of contents)\s*:?\s*$", str((e.get("improved") or {}).get("title", "")), re.I) for e in entries):
        return 0               # the source already opens with its own contents slide
    titles: List[str] = []
    for e in entries:
        imp = e.get("improved") or {}
        if str(imp.get("layout_type", "")).upper() == "QUIZ" or imp.get("is_glossary") or imp.get("is_summary") or imp.get("is_agenda") or imp.get("is_activity"):
            continue
        t = re.sub(r"\s*\(\d+/\d+\)$", "", str(imp.get("section") or imp.get("title") or "")).strip()
        t = re.sub(r"^[^:]{2,30}:\s*overview$", lambda m: m.group(0).split(":")[0], t, flags=re.I)
        # a placeholder ("Slide 1", "Slide 1: Before Newton") names no topic; a split part ("Force: The SI unit") is its parent's
        if re.match(r"^slide\s*\d+\b", t, re.I):
            continue
        if ":" in t and t.split(":", 1)[0].strip().lower() in {x.lower() for x in titles}:
            continue
        if t and t.lower() not in {x.lower() for x in titles}:
            titles.append(t)
    if len(titles) < minimum_sections:
        return 0
    titles = titles[:max_items]
    base = copy.deepcopy(entries[0])
    base["original"] = {**(base.get("original") or {}), "text": "\n".join(titles), "title": "Agenda"}
    base["original"].pop("image", None)
    base["improved"] = {"layout_type": "FLOWCHART", "title": "Agenda", "bullets": titles, "takeaway": "", "verbatim": [], "is_agenda": True,
                        "visual_data": {"family": "PROCESS_LINEAR", "variant": "flowchart", "forced": True, "source": "rules",
                                        "data": {"stages": [{"label": _label(t), "detail": ""} for t in titles], "agenda": True}}}
    entries.insert(0, base)
    return 1


_AGENDA_TITLE = re.compile(r"^\s*(?:content|contents|agenda|outline|syllabus|topics(?: covered)?|table of contents|today'?s plan|lecture plan)\s*:?\s*$", re.I)


def mark_source_agenda(entries: List[dict]) -> int:
    """The source's own "Contents" slide is an agenda: its items are shown as they are, as the roadmap, and are not
    rewritten. Left unmarked, the AI gave it a claim title and padded it with invented cards ("Example: sorting a
    deck of cards")."""
    n = 0
    for e in entries:
        imp = e.get("improved") or {}
        if not _AGENDA_TITLE.match(str(imp.get("title") or "")) or imp.get("is_agenda"):
            continue
        items = [str(b).strip() for b in imp.get("bullets") or [] if str(b).strip()]
        if len(items) < 3:          # the planner joins short points into one line: take them from the slide's own text
            lines = [re.sub(r"^\s*(?:[-*•]|\d+[.)])\s*", "", l).strip() for l in str((e.get("original") or {}).get("text") or "").splitlines()]
            lines = [l for l in lines if l and not _AGENDA_TITLE.match(l)]
            if len(lines) >= 3:
                items = lines
            elif len(items) == 1 and items[0].count(",") >= 2:
                items = [x.strip(" .") for x in re.split(r",\s*", items[0]) if x.strip(" .")]
        items = [x[:1].upper() + x[1:] for x in items]
        if len(items) < 2:
            continue
        imp.update({"is_agenda": True, "title": "Agenda", "layout_type": "FLOWCHART", "bullets": items[:10],
                    "visual_data": {"family": "PROCESS_LINEAR", "variant": "flowchart", "forced": True, "source": "rules",
                                    "data": {"stages": [{"label": _label(x), "detail": ""} for x in items[:10]], "agenda": True}}})
        n += 1
    return n


def mark_source_outcomes(entries: List[dict]) -> int:
    """The source's "Learning outcomes" slide stays that: titled as the teacher wrote it, a tick-list of the outcomes
    in full, kept out of the AI's redesign and out of Key takeaways."""
    from learnova.visuals.engine import _OUTCOMES

    n = 0
    for e in entries:
        imp = e.get("improved") or {}
        title = str((e.get("original") or {}).get("title") or imp.get("source_title") or imp.get("title") or "")
        if imp.get("is_outcomes") or not _OUTCOMES.search(title):
            continue
        items = [str(b).strip() for b in imp.get("bullets") or [] if str(b).strip()]
        if len(items) < 2:
            continue
        imp.update({"is_outcomes": True, "title": _label(title.strip().rstrip(":"), 60), "bullets": items[:8],
                    "visual_data": {"family": "CHECKLIST", "variant": "ticks", "forced": True, "source": "rules",
                                    "data": {"items": [{"text": x} for x in items[:8]]}}})
        n += 1
    return n


def enrich_deck(entries: List[dict]) -> Dict[str, int]:
    gl = build_glossary(entries)
    kt = attach_key_terms(entries, gl)
    pr = attach_prompts(entries)
    tiny = sum(1 for e in entries if str((e.get("improved") or {}).get("layout_type", "")).upper() != "QUIZ") < 5
    gs = glossary_slides(entries, gl, minimum=3 if tiny else 4)
    act = activity_slide(entries, gl)
    ss = summary_slide(entries, minimum_slides=2 if tiny else 3, minimum_picks=2 if tiny else 3)
    ag = agenda_slide(entries, minimum_sections=2 if tiny else 4)
    return {"glossary_terms": len(gl), "slides_with_terms": kt, "prompts": pr, "glossary_slides": gs, "summary_slides": ss, "agenda_slides": ag, "activity_slides": act}
