"""
Check a PowerPoint's rendered-PDF reading against the PowerPoint's own text.

A .pptx is rendered to PDF (LibreOffice) and read page by page, which keeps picture-only slides and drawn diagrams.
Two things get lost on the way, and both are common in hand-made teacher decks:

* a text box that hangs off the slide edge is clipped in the render, so its words simply vanish
  ("worst O(n^2) when pivot is always smallest" came out as "worst O(n^2) w smallest");
* short lines in a plain text box sit close together on the page and are re-joined as one wrapped bullet
  ("Step 1 … Step 2 … Step 3 …" became one run-on line).

The PowerPoint file still holds every paragraph, so for a slide where the render lost words or ran paragraphs
together, its bullets are taken from the file instead. Titles, tables and figures still come from the render.
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Tuple

from learnova.logging_config import logger

_WORD = re.compile(r"[a-z0-9]+")


def _words(text: str) -> List[str]:
    return _WORD.findall((text or "").lower())


def _slide_paragraphs(slide) -> Tuple[str, List[Tuple[int, str]]]:
    """(title, [(level, text)]) for one slide, shapes in reading order (top to bottom, then left to right)."""
    title = ""
    try:
        if slide.shapes.title is not None:
            title = (slide.shapes.title.text_frame.text or "").strip()
    except Exception:
        title = ""
    shapes = []
    for sh in slide.shapes:
        try:
            if getattr(sh, "has_table", False) and sh.has_table:
                continue
            if not getattr(sh, "has_text_frame", False) or not sh.has_text_frame:
                continue
            if slide.shapes.title is not None and sh.shape_id == slide.shapes.title.shape_id:
                continue
        except Exception:
            continue
        shapes.append(((sh.top or 0) // 91440, sh.left or 0, sh))   # rows of ~0.1 in, then left to right
    paras: List[Tuple[int, str]] = []
    for _, _, sh in sorted(shapes, key=lambda x: (x[0], x[1])):
        for p in sh.text_frame.paragraphs:
            text = re.sub(r"\s+", " ", "".join(r.text for r in p.runs) or p.text or "").strip()
            if text:
                paras.append((min(3, int(p.level or 0)), text))
    return title, paras


def _needs_file_text(items: List[Dict[str, Any]], paras: List[Tuple[int, str]], title: str) -> bool:
    if not paras:
        return False
    pdf_words = set(_words(" ".join(i["text"] for i in items) + " " + title))
    file_words = [w for _, t in paras for w in _words(t)]
    lost = [w for w in file_words if w not in pdf_words]
    if len(lost) >= 2 and len(lost) >= 0.04 * max(1, len(file_words)):
        return True
    # paragraphs run together: one rendered bullet holds two or more of the file's paragraphs
    norm = [" ".join(_words(t)) for _, t in paras if len(_words(t)) >= 2]
    for it in items:
        joined = " ".join(_words(it["text"]))
        if sum(1 for n in norm if n and n in joined) >= 2:
            return True
    return False


def _clean(paras: List[Tuple[int, str]]) -> List[Dict[str, Any]]:
    """The file's paragraphs as bullets: a sentence the author broke with Enter is joined again, and a paragraph
    pasted twice on one slide is kept once."""
    from learnova.parsers.slide_pdf import _broken_off

    out: List[Dict[str, Any]] = []
    seen = set()
    for lvl, text in paras:
        if out and out[-1]["level"] == lvl and _broken_off(out[-1]["text"], text):
            out[-1]["text"] = f"{out[-1]['text'].rstrip()} {text.strip()}"
            continue
        key = " ".join(_words(text))
        if key in seen:
            continue
        seen.add(key)
        out.append({"level": lvl, "text": text})
    return out


def reconcile(pages: List[Dict[str, Any]], pptx_path: str) -> int:
    """Repair ``pages`` (from ``read_slide_pdf``) in place from the PowerPoint's own paragraphs. Returns how many
    slides were repaired. Leaves everything alone when the page count does not match the slide count."""
    try:
        from pptx import Presentation

        prs = Presentation(pptx_path)
    except Exception as exc:
        logger.warning("pptx reconcile: could not open the PowerPoint (%s)", exc)
        return 0
    slides = list(prs.slides)
    if len(slides) != len(pages):
        return 0
    fixed = 0
    for page, slide in zip(pages, slides):
        if page.get("kind") == "title" or page.get("tables"):
            continue
        try:
            ftitle, paras = _slide_paragraphs(slide)
        except Exception:
            continue
        title = page.get("title") or ftitle or ""
        tnorm = " ".join(_words(title))
        paras = [(lvl, t) for lvl, t in paras if " ".join(_words(t)) != tnorm]      # the title drawn as a text box
        if not page.get("title") and paras and len(paras[0][1]) <= 60:
            page["title"], paras = paras[0][1], paras[1:]
        items = page.get("items") or []
        if _needs_file_text(items, paras, title):
            page["items"] = _clean(paras)
            fixed += 1
        tnorm = " ".join(_words(page.get("title") or ""))
        page["items"] = [i for i in page.get("items") or [] if " ".join(_words(i["text"])) != tnorm] if tnorm else page.get("items")
    if fixed:
        logger.info("pptx reconcile: %d slide(s) took their bullets from the PowerPoint file", fixed)
    return fixed


def drop_repeats(pages: List[Dict[str, Any]]) -> int:
    """A slide pasted twice in a row (same title, same bullets) is kept once. Returns how many were dropped."""
    out, dropped, prev = [], 0, None
    for p in pages:
        key = (" ".join(_words(p.get("title") or "")), tuple(" ".join(_words(i["text"])) for i in p.get("items") or []),
               len(p.get("tables") or []))
        if prev is not None and key == prev and key[1]:
            dropped += 1
            continue
        out.append(p)
        prev = key
    pages[:] = out
    return dropped


__all__ = ["reconcile", "drop_repeats"]
