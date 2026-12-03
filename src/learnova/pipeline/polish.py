"""Deck polish from the research pass: assertion-style titles, no stranded one-liners, richer speaker notes.

Rules (from how Gamma / Copilot / Gemini / assertion-evidence guidance build decks):
* a title says something, in sentence case, never a bare "Introduction" / "Overview";
* a thin slide is merged with its own continuation instead of being blown up with bigger type;
* detail that does not fit on the slide goes to the speaker notes.
"""

from __future__ import annotations

import re
from typing import Dict, List, Optional

_GENERIC = re.compile(r"^(?:introduction|intro|overview|summary|background|conclusion|key points|details|basics|basic concepts|notes|contents?)\s*:?$", re.I)
_HANG = {"a", "an", "the", "of", "to", "in", "on", "at", "by", "for", "with", "from", "or", "and", "as", "is", "are",
         "be", "its", "their", "which", "that", "either", "both", "very", "more", "most", "can", "will"}
_PART = re.compile(r"\s*\((\d+)/(\d+)\)\s*$")
_DEFINES = re.compile(r"^(?:an?|the)?\s*([A-Z][\w\- ]{2,40}?)\s+(?:is|are|means|refers to)\s+(.{12,})$")


def _words(t: str) -> int:
    return len(str(t).split())


def _sentence_case(t: str) -> str:
    """ALL-CAPS titles become sentence case; short tokens (POS, HMM, CYK) stay as acronyms."""
    if not (t.isupper() and len(t) > 4):
        return t
    from learnova.parsers.slide_pdf import _vocab

    words = _vocab()
    toks = [w if not w.isalpha() or (len(w) <= 4 and w.lower() not in words) else w.lower() for w in t.split()]
    out = " ".join(toks)
    return out[:1].upper() + out[1:]


def _clean_title(t: str) -> str:
    t = re.sub(r"^[^\w(\[“\"']+", "", t).strip()
    t = re.sub(r"\b(\w+)(\s+\1\b)+", r"\1", t, flags=re.I)          # "Features Features" → "Features"
    return _sentence_case(t.strip(" .:;"))


def _first_claim(imp: dict) -> str:
    for b in imp.get("bullets") or []:
        b = re.sub(r"\s+", " ", str(b)).strip()
        if _words(b) >= 4:
            m = _DEFINES.match(b)
            claim = (m.group(0) if m else b)
            claim = re.split(r"(?<=[.!?;:])\s", claim)[0].rstrip(".;:")
            w = claim.split()
            if len(w) <= 12:
                return " ".join(w)
            # cut at a whole phrase, never "…of a list or…": end before a clause ("which", "and it", ", ") inside the
            # first 12 words, and never on a word that leaves the phrase hanging
            head = w[:12]
            for k in range(len(head) - 1, 4, -1):
                if head[k].lower() in {"which", "that", "because", "while", "where", "and", "but", "so"} or head[k - 1].endswith(","):
                    head = head[:k]
                    break
            while len(head) > 4 and head[-1].lower().strip(",") in _HANG:
                head.pop()
            return " ".join(head).rstrip(",;:")
    return ""


def retitle(entries: List[dict]) -> int:
    changed = 0
    for e in entries:
        imp = e.get("improved") or {}
        if str(imp.get("layout_type", "")).upper() == "QUIZ" or imp.get("is_agenda") or imp.get("is_outcomes") or imp.get("is_summary") or imp.get("is_glossary") or imp.get("is_activity"):
            continue
        old = str(imp.get("title", ""))
        m = _PART.search(old)
        base = _PART.sub("", old)
        title = _clean_title(base)
        if _GENERIC.match(title):
            claim = _first_claim(imp)
            if claim:
                title = claim
        new = f"{title} ({m.group(1)}/{m.group(2)})" if m else title
        if new and new != old:
            imp["title"] = new
            changed += 1
    return changed


def _thin(entry: dict) -> bool:
    imp, orig = entry.get("improved") or {}, entry.get("original") or {}
    if str(imp.get("layout_type", "")).upper() not in {"MINIMAL_TEXT", "TEXT", "BULLETS", "CONTENT"}:
        return False
    if orig.get("image") or imp.get("table_rows") or imp.get("illustration") or imp.get("visual_data"):
        return False
    return 0 < _words(" ".join(map(str, imp.get("bullets") or []))) < 24


def merge_thin_parts(entries: List[dict]) -> int:
    """Consecutive thin slides of one topic ("X (1/3)", "X (2/3)") become one slide, up to 6 bullets."""
    merged, i = 0, 0
    while i < len(entries) - 1:
        a, b = entries[i], entries[i + 1]
        ta, tb = str((a.get("improved") or {}).get("title", "")), str((b.get("improved") or {}).get("title", ""))
        if _thin(a) and _thin(b) and _PART.sub("", ta).strip().lower() == _PART.sub("", tb).strip().lower():
            ia, ib = a["improved"], b["improved"]
            bullets = list(ia.get("bullets") or []) + [x for x in (ib.get("bullets") or []) if x not in (ia.get("bullets") or [])]
            if len(bullets) <= 6:
                ia["bullets"] = bullets
                a["original"] = {**(a.get("original") or {}), "text": "\n".join(map(str, bullets))}
                del entries[i + 1]
                merged += 1
                continue
        i += 1
    # renumber the parts that remain
    groups: Dict[str, List[dict]] = {}
    for e in entries:
        t = str((e.get("improved") or {}).get("title", ""))
        if _PART.search(t):
            groups.setdefault(_PART.sub("", t).strip().lower(), []).append(e)
    for g in groups.values():
        for k, e in enumerate(g, 1):
            base = _PART.sub("", e["improved"]["title"])
            e["improved"]["title"] = base if len(g) == 1 else f"{base} ({k}/{len(g)})"
    return merged


_STOPW = {"with", "from", "that", "this", "what", "which", "their", "there", "these", "those", "about", "into", "over", "under", "part",
          "slide", "lecture", "module", "introduction", "overview", "example", "examples", "types", "type", "using", "based"}


def _keywords(title: str) -> List[str]:
    return [w.lower() for w in re.findall(r"[A-Za-z][A-Za-z\-]{3,}", _PART.sub("", title)) if w.lower() not in _STOPW]


def _clean_sentence(sent: str) -> bool:
    """A sentence worth showing: prose, not OCR debris, code, a list of terms or a table row."""
    if not (9 <= _words(sent) <= 32) or not re.match(r"^[A-Z“\"(]", sent) or not re.search(r"[a-z][.!?]$", sent):
        return False
    if re.search(r"[⇒→←<>|{}=_]|--|\s/\s|\b(?:wf|pos|lemma|lexsn)\b", sent):
        return False
    letters = sum(ch.isalpha() for ch in sent)
    if letters < 0.75 * len(sent.replace(" ", "")):
        return False
    return bool(re.search(r"\b(?:is|are|was|were|has|have|can|will|uses?|means?|gives?|makes?|helps?|depends?|refers?|shows?|takes?|works?|needs?|allows?|produces?)\b", sent))


def _sig(sent: str) -> str:
    return re.sub(r"[^a-z]", "", sent.lower())[:70]


def add_context(entries: List[dict], max_words: int = 25) -> int:
    """A thin slide gets ONE sentence from elsewhere in the same source that explains its topic further.

    Nothing is invented: the sentence is the document's own, it names the slide's topic, it is clean prose, and it is not
    already on the slide. It is shown as an "Also in this lecture" callout — more substance, not bigger type."""
    pool: List[tuple] = []
    for i, e in enumerate(entries):
        imp = e.get("improved") or {}
        if str(imp.get("layout_type", "")).upper() == "QUIZ":
            continue
        text = " ".join(map(str, imp.get("bullets") or []))
        for sent in re.split(r"(?<=[.!?])\s+", re.sub(r"\s+", " ", text)):
            sent = sent.strip()
            if _clean_sentence(sent):
                pool.append((i, sent))
    used: set = set()
    added = 0
    for i, e in enumerate(entries):
        imp, orig = e.get("improved") or {}, e.get("original") or {}
        if (str(imp.get("layout_type", "")).upper() == "QUIZ" or imp.get("is_agenda") or imp.get("is_outcomes") or imp.get("is_summary") or imp.get("is_glossary")
                or imp.get("is_activity") or orig.get("image") or orig.get("slide_kind") in {"title", "section", "figure"}):
            continue
        on_slide = " ".join(map(str, imp.get("bullets") or []))
        if _words(on_slide) >= max_words:
            continue
        keys = _keywords(str(imp.get("title", "")))
        if not keys:
            continue
        need = 2 if len(keys) >= 3 else 1                # a long title must share two of its words, not just one
        sig_slide = _sig(on_slide)
        for j, sent in sorted(pool, key=lambda js: abs(js[0] - i)):     # nearest slides first: the same part of the lecture
            sg = _sig(sent)
            if j == i or sg in used or sg[:40] in sig_slide:
                continue
            low = sent.lower()
            hits = sum(1 for k in keys if re.search(rf"\b{re.escape(k)}", low))
            if hits >= need and (len(keys[0]) >= 5 or hits >= 2):
                imp["context"] = [sent]
                used.add(sg)
                added += 1
                break
    return added


_WEAK_LEAD = re.compile(r"(?i)^(?:because|if|most|so|then|when|while|which|this|that|these|those|we|it|its|there|here|also|and|but|or|for|to|of|in|on|at|by|as|thus|hence|where|such|some|many|each|every|all|any|no|not|let|now|i|you|they|our|your)\b")
_COUNTER = re.compile(r"\s*\((?:\d+\s*/\s*\d+|continued|cont\.?)\)", re.I)


def _join(base: str, sub: str) -> str:
    """A part's title: "Topic: what this part covers". A generic topic ("INTRODUCTION", "Overview") adds nothing, so
    the part is named by its own words alone; a shouted topic is sentence-cased."""
    sub = sub[:1].upper() + sub[1:]
    base = _sentence_case(base.strip())
    if _GENERIC.match(base):
        return sub
    return f"{base}: {sub}" if len(base) + len(sub) <= 70 else sub


def _table_rows(entry: dict) -> List[List[str]]:
    """The pipe table a table slide carries in its text ("| Word | POS Category |" …), header row first."""
    text = str((entry.get("original") or {}).get("text") or "")
    rows = []
    for line in text.splitlines():
        line = line.strip()
        if line.startswith("|") and not re.fullmatch(r"\|[\s:|-]+\|?", line):
            rows.append([c.strip() for c in line.strip("|").split("|")])
    return rows


def _table_part_name(entry: dict, base: str, used: set) -> str:
    """A table part is named by what it lists: its column headings ("Word and POS Category"), or, when an earlier
    part already used those, by the first and last entry of its first column ("Our to From")."""
    rows = _table_rows(entry)
    if len(rows) < 2:
        return ""
    head = [c for c in rows[0] if c and len(c) <= 24 and not re.fullmatch(r"[\d.\s,%-]+", c)]
    if 2 <= len(head) <= 4:
        name = _join(base, ", ".join(head[:-1]) + " and " + head[-1])
        if name.lower() not in used:
            return name
    first = [r[0] for r in rows[1:] if r and r[0] and len(r[0]) <= 24]
    if len(first) >= 2 and first[0] != first[-1]:
        name = _join(base, f"{first[0]} to {first[-1]}")
        if name.lower() not in used:
            return name
    return ""


def _part_name(entry: dict, base: str, used: Optional[set] = None) -> str:
    """What this part of a split topic is about, from its own first point: "Hypothesis" -> "Hypothesis: hypothesis space (H)";
    a table part from its columns or rows. A one-word fragment ("Fixed"), a formula, or a name already used in this
    run of parts is no name."""
    from learnova.visuals.engine import heading_for

    imp = entry.get("improved") or {}
    used = used if used is not None else set()
    for b in (imp.get("bullets") or [])[:3]:
        b = re.sub(r"^\W+", "", str(b)).strip()
        if not b:
            continue
        lead = b.split(":", 1)[0].strip() if ":" in b[:60] else ""
        sub = lead if lead and 1 <= len(lead.split()) <= 6 else heading_for(b)
        sub = re.sub(r"[\s,;:.-]+$", "", sub or "")
        if not sub or len(sub) < 4 or sub.lower() in base.lower() or base.lower() in sub.lower():
            continue
        if not lead and len(sub.split()) < 2:                    # "Fixed" from "(for fixed, this is ...)" names nothing
            continue
        if _WEAK_LEAD.match(sub) or (not lead and len(re.findall(r"[A-Za-z]{3,}", sub)) < 2):   # "Because tags", "If α", "W at local"
            continue
        if re.search(r"[=|{}]|\d{3,}|\w\(|[\"'`]|_\w", sub):     # a formula, number dump or line of code is not a name
            continue
        name = _join(base, sub)
        if name.lower() not in used:
            return name
    return _table_part_name(entry, base, used)


def name_parts(entries: List[dict]) -> int:
    """No "Topic (2/5)" or "Topic (continued)" titles: each part of a split topic is named after what it covers (its
    first point, or its columns/rows for a table). The first part, and a part with nothing to name it by (a picture),
    keep the topic name. A counter inside a title ("Tag set (2/3): Adj") is removed too."""
    named = 0
    used: set = set()
    run_base = ""
    for e in entries:
        imp = e.get("improved") or {}
        title = str(imp.get("title", ""))
        if str(imp.get("layout_type", "")).upper() == "QUIZ":
            continue
        if not _COUNTER.search(title):
            run_base, used = title, {title.lower()}
            continue
        m = _PART.search(title) or re.search(r"\((\d+)\s*/\s*\d+\)", title)
        base = re.sub(r"\s+", " ", title[:_COUNTER.search(title).start()]).strip(" :-")   # "Tag set (2/3): Adj" -> "Tag set"
        if base != run_base:
            run_base, used = base, {base.lower()}
            new = ""                                             # first slide of the topic keeps its name
        else:
            new = "" if (m and m.group(1) == "1") else _part_name(e, base, used)
        imp.setdefault("topic", base)
        imp["title"] = new or base
        used.add(imp["title"].lower())
        named += 1
    return named


_PAGE_TITLE = re.compile(r"^\s*(?:page|slide|section)\s*\d+\b(?:\s*\((?:notes|continued|\d+/\d+)\))*(?:\s*\(\d+\))?\s*(?::.*)?$", re.I)


def retitle_page_numbers(entries: List[dict]) -> int:
    """"Page 1 (notes) (2)" says nothing: such a title becomes a short heading from the slide's own first sentence."""
    from learnova.visuals.engine import heading_for

    n = 0
    for e in entries:
        imp = e.get("improved") or {}
        if not _PAGE_TITLE.match(str(imp.get("title") or "")):
            continue
        first = next((str(b) for b in (imp.get("bullets") or []) if len(re.findall(r"[A-Za-z]{3,}", str(b))) >= 3), "")
        if not first:
            first = str((e.get("original") or {}).get("text") or "")
        head = heading_for(re.split(r"(?<=[.!?])\s", first.strip())[0])[:70] if first else ""
        if head and len(head.split()) >= 2:
            imp["source_title"] = imp.get("title")
            imp["title"] = head[:1].upper() + head[1:]
            n += 1
    return n


def tidy_titles(entries: List[dict]) -> int:
    """Titles a reader took from the wrong line: a table header row ("Features | Weight") reads as "Features and
    Weight"; a sentence fragment that starts mid-sentence ("sample of text or speech. The items…") becomes a short
    heading from its own words, or the previous slide's title."""
    from learnova.visuals.engine import heading_for

    n, prev = 0, ""
    for e in entries:
        imp = e.get("improved") or {}
        title = str(imp.get("title") or "")
        if str(imp.get("layout_type", "")).upper() == "QUIZ" or not title:
            continue
        new = title
        if " | " in new:
            parts = [p.strip() for p in new.split("|") if p.strip()]
            new = ", ".join(parts[:-1]) + " and " + parts[-1] if len(parts) > 1 else (parts[0] if parts else prev)
        if re.match(r"(?i)^\s*(?:print|import|from|def|return|plt\.|np\.|df\[)|^\s*[A-Za-z_]\w*\(", new):   # a line of code
            new = prev or new
        elif new[:1].islower() and (len(new.split()) > 6 or ". " in new):
            head = heading_for(re.split(r"(?<=[.!?])\s", new)[0]) or ""
            new = head[:1].upper() + head[1:] if len(head.split()) >= 2 and not head[:1].islower() else (prev or new)
        if new != title:
            imp.setdefault("source_title", title)
            imp["title"] = new
            n += 1
        prev = imp["title"]
    return n


def polish_deck(entries: List[dict]) -> Dict[str, int]:
    merged = merge_thin_parts(entries)
    retitle_page_numbers(entries)
    tidy_titles(entries)
    stats = {"retitled": retitle(entries), "merged_thin": merged, "context_added": add_context(entries)}
    stats["parts_named"] = name_parts(entries)
    return stats
