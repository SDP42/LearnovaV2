"""
Content Decision Engine.

Reads a slide's content and decides **what visual it should be** and **what data
that visual needs** — deterministically, with no model and no network, so the
whole deck is decided in milliseconds and never waits on an API.

Every detector returns ``(family, variant, confidence, data, reason)`` or None.
The strongest detection wins; if nothing structural is found the slide still
gets a *lossless* visual (``KEY_POINTS``), so no slide is ever plain text.

Design rules
------------
* Lossless by default — structured visuals carry the full sentence as detail
  text, so choosing a visual never silently drops a fact.
* STEM families (plots, algorithm traces, worked examples…) are left to the
  Visual Modality Selector, which already extracts their payloads.
* "When NOT to visualise" is explicit: verbatim definitions / laws / formulae
  keep their exact wording, shown in a callout rather than a diagram.
"""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

_SENT = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9\"“(])")
_WORD = re.compile(r"[A-Za-z][A-Za-z'\-]*")
_STOP = {"the", "a", "an", "of", "and", "or", "to", "in", "on", "at", "for", "by", "with", "is", "are", "was",
         "were", "be", "been", "it", "its", "this", "that", "these", "those", "as", "from", "which", "who"}
_LEAD_CUE = re.compile(
    r"^(?:(?:step|stage|phase)\s*\d+\s*[:.\-)]?\s*|(?:first(?:ly)?|second(?:ly)?|third(?:ly)?|fourth(?:ly)?|fifth|sixth|seventh|eighth|ninth|tenth|to begin with|to start with|next|then|"
    r"finally|lastly|after that|afterwards|meanwhile|however|in addition|also|therefore|thus|hence|"
    r"as a result|consequently|furthermore|moreover)\b[,:]?\s*)", re.I)
_VERBISH = re.compile(
    r"\b(?:is|are|was|were|has|have|had|holds?|reach(?:ed|es)?|grew|grow(?:s|n)?|fell|rose|accounts?|"
    r"added|adds?|became|become|improved?|reduced?|increased?|decreased?|totall?ed|stands?|makes?|gives?|"
    r"uses?|needs?|requires?|produces?|contains?|includes?)\b", re.I)


# ─────────────────────────────────────────────────────────────────────────────
# Helpers
# ─────────────────────────────────────────────────────────────────────────────
def split_sentences(text: str) -> List[str]:
    out: List[str] = []
    for block in re.split(r"\n+", text or ""):
        block = re.sub(r"^\s*(?:[-*•▪◦]|\d+[.)])\s+", "", block.strip())
        if not block:
            continue
        out.extend(s.strip() for s in _SENT.split(block) if s.strip())
    # "A has 4, B has 7, and C has 9." → one item per clause when each carries a figure
    expanded: List[str] = []
    for s in out:
        parts = [p.strip() for p in re.split(r",\s*(?:and\s+)?|\s+and\s+(?=[A-Z]\w*\s+(?:has|have|holds?|is|are)\b)", s) if p.strip()]
        if len(parts) >= 3 and sum(1 for p in parts if re.search(r"\d", p)) == len(parts) and all(_VERBISH.search(p) for p in parts):
            expanded.extend(_cap(_strip_end(p)) + "." for p in parts)
        else:
            expanded.append(s)
    # the pipeline passes the section text AND its bullets: keep each sentence once
    seen, uniq = set(), []
    for s in expanded:
        k = re.sub(r"[^a-z0-9]+", " ", s.lower()).strip()
        if k and k not in seen:
            seen.add(k)
            uniq.append(s)
    return uniq


def _strip_end(s: str) -> str:
    return re.sub(r"[\s.;:,]+$", "", s.strip())


def _cap(s: str) -> str:
    s = s.strip()
    return s[:1].upper() + s[1:] if s else s


_DANGLE = {"may", "might", "could", "would", "shall", "favours", "favors", "gives", "makes", "causes", "leads", "shows", "has", "have", "can", "will", "may", "must", "should",
           "does", "do", "uses", "needs", "requires", "helps", "allows", "lets", "means", "creates", "produces", "provides", "gets", "get"}
_PARTICIPLE = re.compile(r"^(?:\w+ed|taken|made|done|given|seen|known|shown|built|used|held|kept|sent|written|found|heated|cooled|set|put|read|cut)$", re.I)


def short_label(text: str, max_words: int = 6, drop_aux: bool = False) -> str:
    """A compact heading for a sentence: leading cue and filler removed, cut at a clause break, never ending on a dangling verb."""
    t = _LEAD_CUE.sub("", _strip_end(text))
    t = re.split(r"[;:,]| — | - |\bwhich\b|\bwhile\b|\bwhereas\b|\bbecause\b|\bso that\b", t)[0]
    words = t.split()
    if drop_aux:         # "Nitrogen is taken from the air" → "Nitrogen taken from the air"
        words = [w for i, w in enumerate(words) if not (w.lower() in {"is", "are", "was", "were", "gets", "get"} and i + 1 < len(words) and _PARTICIPLE.match(words[i + 1]))]
        if words and words[0].lower() in {"the", "a", "an"} and len(words) > 3:
            words = words[1:]
    if len(words) > max_words:
        words = words[:max_words]
    while words and (words[-1].lower() in _STOP or words[-1].lower() in _DANGLE):
        words.pop()
    return _cap(" ".join(words)) or _cap(_strip_end(text)[:40])


_PRON = re.compile(r"^(?:it|they|this|these|those|he|she|we|you|there)\s+(?:can|will|may|should|must|also|often|usually)?\s*", re.I)


def heading_for(sentence: str) -> str:
    """A 2–3 word heading that does not just repeat the sentence's opening words."""
    t = _PRON.sub("", _LEAD_CUE.sub("", _strip_end(sentence)))
    words = [w for w in t.split() if w]
    # prefer the first verb/noun pair: drop leading determiners
    while words and words[0].lower() in _STOP:
        words.pop(0)
    out = words[:3]
    for k, w in enumerate(out):                      # "Inductive bias (also" → "Inductive bias"
        if w.count("(") > w.count(")"):
            out = out[:k]
            break
    while out and (out[-1].lower() in _STOP or out[-1].lower() in _DANGLE or out[-1].lower() in {"not", "also", "only", "very", "but", "and", "or", "yet", "nor", "so", "because", "while", "although", "than", "that", "which", "when", "if"}
                   or (out[-1].lower().endswith("ly") and len(out) > 1)):
        out.pop()
    return _cap(" ".join(out)) or short_label(sentence, 3)


def _content_words(s: str) -> List[str]:
    return [w for w in _WORD.findall(s.lower()) if w not in _STOP]


@dataclass
class Decision:
    family: str
    variant: str
    confidence: float
    data: Dict[str, Any]
    reason: str
    alternatives: List[Tuple[str, float]] = field(default_factory=list)
    lossless: bool = True
    takeaway: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return {"family": self.family, "variant": self.variant, "confidence": round(self.confidence, 2),
                "reason": self.reason, "alternatives": [(f, round(c, 2)) for f, c in self.alternatives],
                "lossless": self.lossless}


Det = Optional[Tuple[str, str, float, Dict[str, Any], str]]


# ─────────────────────────────────────────────────────────────────────────────
# Detectors
# ─────────────────────────────────────────────────────────────────────────────
# a figure stands on its own ("Cat6" is a name, not a 6) and a unit is a whole word ("10,000 Mbps" is not "10,000 M")
_NUM = (r"(?<![A-Za-z\d.])[$₹€£]?\s?\d[\d,]*(?:\.\d+)?(?:\s?(?:%|×|(?:percent|billion|million|thousand|trillion|bn|mn|"
        r"[kmgt]bps|[kmgt]b|[kmg]hz|ms|km|kg|k|m|x)\b))?")
_NUM_RE = re.compile(_NUM, re.I)
_YEAR_RE = re.compile(r"\b(1[0-9]{3}|20[0-9]{2})\b")


_REF_NUM = re.compile(r"\b(?:[QH][1-4]|FY\s?\d{2,4})\b|\b(?:tables?|figures?|fig\.?|sections?|pages?|steps?|chapters?|appendix|eq\.?|equations?|slides?)\s*\d+(?:\.\d+)*|\[\d+(?:[,\u2013-]\s*\d+)*\]|\(\d+\)", re.I)


_ENUM = re.compile(r"^\s*(?:\(?\d{1,2}[.)]|\(?[a-hA-H][.)])\s+")


def _numbers(s: str) -> List[str]:
    out = []
    s = _ENUM.sub("", s)                                  # "1. Lexical semantics" — a list marker, not a quantity
    s = _REF_NUM.sub(" ", s)  # cross-references are not quantities
    for m in _NUM_RE.finditer(s):
        t = m.group(0).strip()
        if re.fullmatch(r"\d{4}", t) and _YEAR_RE.fullmatch(t):  # a year, not a quantity
            continue
        if re.search(r"\d", t):
            out.append(t)
    return out


def _to_float(tok: str) -> Optional[float]:
    t = tok.lower().replace(",", "").replace("$", "").replace("₹", "").replace("€", "").replace("£", "")
    m = re.search(r"-?\d+(?:\.\d+)?", t)
    if not m:
        return None
    v = float(m.group(0))
    for w, mul in (("trillion", 1e12), ("billion", 1e9), ("bn", 1e9), ("million", 1e6), ("mn", 1e6), ("thousand", 1e3)):
        if w in t:
            return v * mul
    return v


def _split_steps(sents: List[str]) -> List[str]:
    return [_strip_end(_LEAD_CUE.sub("", s)) for s in sents]


_STEP_CUES = re.compile(
    r"\b(step\s*\d|first(?:ly)?|second(?:ly)?|third(?:ly)?|next|then|finally|lastly|after that|stage\s*\d|phase\s*\d)\b", re.I)
_LOOP_CUES = re.compile(r"\b(cycle|loop|repeat(?:s|ing)?|iterat\w+|continuous(?:ly)?|recurr\w+|feedback|again and again|returns?)\b", re.I)


_DECIDE = re.compile(r"^(?:if|whether|check (?:if|whether|that)|test (?:if|whether)|is|are|does|do|has|have|can|was|were|did)\b|\?\s*$|"
                     r"\bif\b.+\b(?:then|otherwise|else)\b|\b(?:until|unless)\b", re.I)
_LOOP = re.compile(r"\b(?:repeat|go back|return to|loop back|iterate|again|until)\b", re.I)


def _question(s: str) -> Tuple[str, str, str]:
    """'If the cost fell, keep alpha; otherwise halve it' → ('Cost fell?', 'keep alpha', 'halve it')."""
    t = _LEAD_CUE.sub("", s).strip().rstrip(".")
    m = re.match(r"(?i)^(?:repeat|continue|iterate)\b.*?\b(until|while)\b\s+(.+)$", t)
    if m:                                                       # "repeat steps 2-4 until the cost stops falling"
        return _cap(m.group(2).rstrip(".")) + "?", "", ""
    m = re.match(r"(?i)^(?:if|whether|check (?:if|whether|that)|test (?:if|whether))\s+(.+?)(?:,\s*|\s+then\s+)(.+)$", t)
    if m:
        cond, rest = m.group(1), m.group(2)
        parts = re.split(r"(?i)[;,]?\s*\b(?:otherwise|else)\b,?\s*", rest, maxsplit=1)
        yes, no = (parts + [""])[:2]
        return _cap(cond) + "?", _strip_end(re.sub(r"(?i)^then\s+", "", yes)), _strip_end(no)
    m = re.match(r"(?i)^(?:if|whether)\s+(.+)$", t)
    if m:
        return _cap(m.group(1)) + "?", "", ""
    return (t if t.endswith("?") else t + "?"), "", ""


def det_flowchart(title: str, sents: List[str]) -> Det:
    """A procedure that branches or loops is a flowchart — start, process boxes, decision diamonds with Yes / No — not a row of
    chevrons, which cannot show a decision or a loop back."""
    steps = [x for x in sents if len(x.split()) >= 2][:9]
    if len(steps) < 3:
        return None
    wh = re.compile(r"^(?:what|which|why|how|who|when|where|explain|define|describe|list|state|name|give)\b", re.I)
    if sum(1 for x in steps if x.rstrip().endswith("?") and wh.match(_LEAD_CUE.sub("", x))) >= 1:
        return None                                   # questions and answers (a lab's viva) are not a procedure
    if sum(1 for x in steps if _STEP_CUES.search(x) or _LEAD_CUE.match(x)) < 2 and not _PROC_TITLE.search(title):
        return None
    branch = re.compile(r"\b(?:otherwise|else|until|unless|whether|repeat|go back|return to|loop back)\b|\?\s*$|^(?:check|test)\b", re.I)
    # "If the germ returns, the body responds quickly" states a fact; a decision has a second branch, a loop or a test
    decisions = [i for i, x in enumerate(steps) if _DECIDE.search(_LEAD_CUE.sub("", x)) and branch.search(_LEAD_CUE.sub("", x))]
    if not decisions or len(decisions) > len(steps) // 2 + 1:
        return None
    if not (_PROC_TITLE.search(title) or any(_STEP_CUES.search(x) or _LEAD_CUE.match(x) for x in steps) or _LOOP.search(" ".join(steps))):
        return None
    # Decision node: the main flow continues down `cont` ("Yes"/"No"); the other branch either loops back to process step `back`
    # (1-based) or leads to a side box `side_text`.
    nodes: List[Dict[str, Any]] = [{"kind": "start", "text": "Start"}]
    for i, x in enumerate(steps):
        if i not in decisions:
            nodes.append({"kind": "process", "text": _cap(_strip_end(_LEAD_CUE.sub("", x)))})
            continue
        q, yes, no = _question(x)
        q = short_label(q, 8) + "?" if len(q.split()) > 9 else q
        q = re.sub(r"^(?:The|A|An)\s+", "", q)
        q = q[:1].upper() + q[1:]
        step = re.search(r"(?i)\bstep\s*(\d+)", x)
        back = int(step.group(1)) if step else 1
        if yes and _LOOP.search(yes):                     # "if still falling, go back to step 2; otherwise stop"
            nodes.append({"kind": "decision", "text": q, "cont": "No", "side": "Yes", "back": back})
            if no:
                nodes.append({"kind": "process", "text": _cap(no)})
        elif no and _LOOP.search(no) or (not yes and not no):   # "repeat … until X" or "if X … otherwise go back"
            nodes.append({"kind": "decision", "text": q, "cont": "Yes", "side": "No", "back": back})
            if yes:
                nodes.append({"kind": "process", "text": _cap(yes)})
        else:                                              # a real branch: the other case gets its own box
            nodes.append({"kind": "decision", "text": q, "cont": "Yes", "side": "No", "side_text": _cap(no) if no else ""})
            if yes:
                nodes.append({"kind": "process", "text": _cap(yes)})
    nodes.append({"kind": "end", "text": "End"})
    return ("FLOWCHART", "decision", 0.9, {"nodes": nodes},
            f"{len(steps)} steps with {len(decisions)} decision(s) — drawn as a flowchart with Yes / No branches")


def det_process(title: str, sents: List[str]) -> Det:
    cued = [s for s in sents if _STEP_CUES.search(s)]
    # A procedure: ≥3 sentences with sequence cues, OR ≥4 short imperative-ish sentences that each start with a cue.
    starts = sum(1 for s in sents if _LEAD_CUE.match(s))
    body = [s for s in sents if len(s.split()) >= 3]
    # "…then X. Finally Y." with no "first": a closing cue plus ≥4 short action sentences is still a procedure
    closing = any(re.match(r"^(?:finally|lastly|in the end)\b", s, re.I) for s in sents)
    sparse_ok = closing and len(cued) >= 2 and len(body) >= 4
    if len(cued) < 3 and starts < 3 and not sparse_ok:
        return None
    if len(body) < 3:
        return None
    # Skip an intro line like "Photosynthesis happens in stages." when it has no cue and others do.
    steps = [s for s in body if _STEP_CUES.search(s) or _LEAD_CUE.match(s)] if len(cued) >= 3 and not sparse_ok else body
    if len(steps) < 3:
        return None
    blob = " ".join(sents)
    loop = bool(re.search(r"\b(cycle|loop)\b", title, re.I)) or bool(re.search(
        r"\b(cycle|loop|process|it) (?:repeats|continues|begins again|starts again)|back to the (?:start|beginning)|"
        r"repeats? (?:continuously|again|indefinitely)|the cycle continues", blob, re.I))
    stages = [{"label": short_label(s, 5, drop_aux=True), "detail": _strip_end(_LEAD_CUE.sub("", s))} for s in steps[:8]]
    conf = 0.82 + min(len(cued), 5) * 0.02
    fam = "PROCESS_CYCLIC" if loop else "PROCESS_LINEAR"
    return fam, "cycle" if fam.endswith("CYCLIC") else "flowchart", conf, {"stages": stages}, \
        f"{len(steps)} sequenced steps" + (" that repeat" if fam.endswith("CYCLIC") else "")


_PROC_TITLE = re.compile(r"\b(how|steps?|process|procedure|mak(?:e|es|ing)|work(?:s|ing)?|method|workflow|recipe|install\w*|set ?up|lifecycle|stages|guide|instructions)\b", re.I)


def det_process_implicit(title: str, sents: List[str]) -> Det:
    """A procedure told without sequence words: the title says 'how / process / steps' and the lines are short actions."""
    body = [x for x in sents if len(x.split()) >= 3]
    if not _PROC_TITLE.search(title) or not (4 <= len(body) <= 8):
        return None
    if sum(len(x.split()) for x in body) / len(body) > 20:
        return None
    stages = [{"label": short_label(x, 5, drop_aux=True), "detail": _strip_end(_LEAD_CUE.sub("", x))} for x in body[:8]]
    return "PROCESS_LINEAR", "flowchart", 0.7, {"stages": stages}, "a procedure (title + short action lines)"


def det_cycle(title: str, sents: List[str]) -> Det:
    blob = " ".join(sents) + " " + title
    if not (re.search(r"\b(cycle|loop)\b", title, re.I) or re.search(
            r"\b(?:the )?(?:cycle|loop|process) (?:repeats|continues|begins again|starts again)|back to the (?:start|beginning)|"
            r"repeats? (?:continuously|again|indefinitely)", blob, re.I)):
        return None
    items = [s for s in sents if len(s.split()) >= 3]
    # "Plan the change, do it..., check..., and act..." → one sentence enumerating a loop
    if len(items) < 3 and len(sents) >= 1:
        m = re.search(r"([A-Za-z][^.]*?(?:,\s*[^,.]+){2,}(?:,?\s*and\s+[^.]+)?)\.", sents[0])
        if m:
            parts = [p.strip() for p in re.split(r",\s*(?:and\s+)?|\s+and\s+", m.group(1)) if p.strip()]
            parts = [p for p in parts if len(p.split()) >= 2]
            if 3 <= len(parts) <= 6:
                items = parts
    if len(items) < 3:
        return None
    stages = [{"label": short_label(s, 4), "detail": _strip_end(_LEAD_CUE.sub("", s))} for s in items[:6]]
    return "PROCESS_CYCLIC", "cycle", 0.8, {"stages": stages}, "a process that repeats"


_MONTH = r"(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|Jul(?:y)?|Aug(?:ust)?|Sep(?:tember)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)"
_DATE_TOK = re.compile(rf"\b(?:{_MONTH}\s+\d{{1,2}},?\s+\d{{4}}|{_MONTH}\s+\d{{4}}|1[0-9]{{3}}|20[0-9]{{2}}|\d{{1,2}}(?:st|nd|rd|th)\s+century)\b")


_CITATION = re.compile(r"\b(?:edition|ed\.|press|publications?|publisher|isbn|wiley|mcgraw|springer|pearson|elsevier|oxford|cambridge|"
                       r"o'reilly|tata|phi learning|et al|pp\.|vol\.|journal|proceedings|ieee|acm)\b", re.I)


def is_citation(line: str) -> bool:
    if re.match(r"^\s*\[\d{1,3}\]\s+\S", line) and re.search(r"\b(?:1[89]\d{2}|20\d{2})\b", line):
        return True
    return bool(_CITATION.search(line)) and bool(re.search(r"\b(?:1[89]\d{2}|20\d{2})\b|\bed(?:ition)?\b", line, re.I))


def det_timeline(title: str, sents: List[str]) -> Det:
    events = []
    if sum(1 for x in sents if is_citation(x)) >= max(2, len(sents) // 2):
        return None  # a reference list, not a history
    for s in sents:
        if is_citation(s):
            continue
        m = _DATE_TOK.search(s)
        if not m:
            continue
        date = m.group(0)
        rest = (s[:m.start()] + s[m.end():])
        rest = re.sub(r"^\s*(?:in|on|by|since|during|from|until|around|circa|c\.)\s*,?\s*", "", rest, flags=re.I)
        rest = re.sub(r"\b(?:in|on|by|since)\s*$", "", _strip_end(rest), flags=re.I)
        rest = _strip_end(re.sub(r"\s{2,}", " ", rest).strip(" ,"))
        if len(re.sub(r"[^A-Za-z]", "", rest)) < 4:          # "1500" alone is an axis tick or a count, not an event
            continue
        events.append({"date": date, "title": _cap(rest)})
    if len(events) < 3:
        return None
    return "TIMELINE", "dated", 0.9, {"events": events[:8]}, f"{len(events)} dated events"


_PRO = re.compile(r"\b(advantages?|benefits?|pros?|upsides?|strengths?|merits?|gives?|improves?|boosts?|widens?|"
                  r"saves?|increases?|enables?|reduces? (?:cost|risk)|flexib\w+|efficien\w+|low(?:er)? (?:cost|carbon))\b", re.I)
_CON = re.compile(r"\b(disadvantages?|drawbacks?|cons?|downsides?|weakness(?:es)?|limitations?|risks?|harder|isolation|"
                  r"waste|expensive|cost(?:ly)?|difficult|challenges?|blurred|accidents?|however|but)\b", re.I)


_CON_MARK = re.compile(r"^(?:however|but|unfortunately|on the (?:other hand|downside|flip side)|in contrast|the (?:main |major )?(?:drawbacks?|downsides?|disadvantages?|cons|limitations?|challenges?) (?:is|are)|(?:drawbacks?|downsides?|disadvantages?|cons)\b)", re.I)


def _con_marker_index(sents: List[str]) -> Optional[int]:
    for i, x in enumerate(sents):
        if i > 0 and _CON_MARK.search(x.strip()):
            return i
    return None


# ── equations (chemical and algebraic) ───────────────────────────────────────
_SUB = str.maketrans("0123456789", "₀₁₂₃₄₅₆₇₈₉")
_ARROW_RE = r"(?:<->|<=>|⇌|→|->|=>)"
_TERM_RE = r"\d*[A-Z][A-Za-z0-9₀-₉()]*|\d*[a-z]{3,9}"
_EQ_RE = re.compile(r"(?<![\w])(\d*[A-Z][A-Za-z0-9₀-₉()]*(?:\s*\+\s*(?:" + _TERM_RE + r"))*\s*" + _ARROW_RE +
                    r"\s*(?:" + _TERM_RE + r")(?:\s*\+\s*(?:" + _TERM_RE + r"))*)")


def prettify_equation(eq: str) -> str:
    """N2 + 3H2 <-> 2NH3  →  N₂ + 3H₂ ⇌ 2NH₃ (subscripts after letters, real arrows)."""
    eq = re.sub(r"<->|<=>", "⇌", eq)
    eq = re.sub(r"->|=>", "→", eq)
    eq = re.sub(r"(?<=[A-Za-z\)])(\d+)", lambda m: m.group(1).translate(_SUB), eq)
    return re.sub(r"\s+", " ", eq).strip()


def det_equation(title: str, sents: List[str]) -> Det:
    """A reaction or equation written with an arrow is the slide's point: show it big, with the prose as notes."""
    for i, s in enumerate(sents):
        m = _EQ_RE.search(s)
        if not m or "+" not in m.group(1):
            continue
        eq = prettify_equation(m.group(1))
        lead = _strip_end(re.sub(r"\s+", " ", s.replace(m.group(1), "").strip(" :,-")))
        others = [_strip_end(x) for j, x in enumerate(sents) if j != i]
        label = _cap(re.sub(r"\s+(?:is|are|can be written as|is written as)$", "", lead).strip())
        term = re.sub(r"^[\w ]{2,18}:\s*", "", title).strip() or title
        # the explanatory sentence is the statement; the lead-in ("The overall equation") labels the formula
        statement = others[0] if others and len(others[0].split()) >= 6 else (label if len(label.split()) >= 2 else term)
        notes = others[1:] if others and statement == others[0] else others
        return "FORMULA_CALLOUT", "card", 0.9, {"term": term, "statement": statement, "formula": eq, "label": label if (label.lower() != statement.lower() and label.lower() != term.lower()) else "",
                                                 "notes": notes}, "a reaction / equation with its explanation"
    return None


# ── parallel items → comparison table ────────────────────────────────────────
_PAR_VERBS = r"(?:is|are|has|have|uses|provides|means|costs|takes|offers|runs|needs|requires|works)"
_BEST_FOR = re.compile(r"\b(?:used for|used in|suits?|suited (?:to|for)|best for|ideal for|good for|useful for)\s+(.+?)(?:[.;,]|$)"
                       r"|\bis\s+((?:usually|generally|often|typically)\s+(?:the\s+)?(?:fastest|best|slowest|cheapest|simplest)[^.;,]*)", re.I)
_STABLE = re.compile(r"\b(not stable|unstable|stable)\b", re.I)


def det_parallel_table(title: str, sents: List[str]) -> Det:
    """Three or more sentences that each describe one named item in the same way ("Merge sort is …", "Quick sort is …")."""
    items: List[Tuple[str, str]] = []
    for s in sents:
        m = re.match(r"^(?:The\s+)?([A-Z][\w+#.'-]*(?:\s+[A-Za-z][\w+#.'-]*){0,3}?)\s+" + _PAR_VERBS + r"\s+(.+)$", _strip_end(s))
        if m:
            items.append((m.group(1).strip(), m.group(2).strip()))
    if len(items) < 3 or len(items) < 0.6 * len(sents):
        return None
    names = [n for n, _ in items]
    if len(set(n.lower() for n in names)) != len(names):
        return None
    firsts, lasts = Counter(n.split()[0].lower() for n in names), Counter(n.split()[-1].lower() for n in names)
    if max(firsts.values()) < 3 and max(lasts.values()) < 3:      # the items must look alike ("Bubble sort", "Merge sort", "Quick sort")
        return None
    cols: List[Tuple[str, List[str]]] = []
    time_col = [(re.search(r"O\([^)]*\)", p).group(0) if re.search(r"O\([^)]*\)", p) else "") for _, p in items]
    if sum(1 for t in time_col if t) >= 2:
        cols.append(("Time", [t.replace("^2", "²").replace("^3", "³") if t else "—" for t in time_col]))
    stab = [(_STABLE.search(p).group(1).lower() if _STABLE.search(p) else "") for _, p in items]
    if sum(1 for t in stab if t) >= 2:
        cols.append(("Stable", ["No" if t in {"not stable", "unstable"} else "Yes" if t else "—" for t in stab]))
    best = [(_cap(next(g for g in _BEST_FOR.search(p).groups() if g).strip()) if _BEST_FOR.search(p) else "") for _, p in items]
    if sum(1 for t in best if t) >= 2:
        cols.append(("Best for", [t or "—" for t in best]))
    if len(cols) >= 2:
        shared = lasts.most_common(1)[0]
        first_col = _cap(shared[0]) if shared[1] == len(names) else "Option"        # "Sort" when every item is "… sort"
        headers = [first_col] + [c[0] for c in cols]
        rows = [[_cap(names[i])] + [c[1][i] for c in cols] for i in range(len(items))]
        return "COMPARE_TABLE", "comparison", 0.9, {"headers": headers, "rows": rows}, f"{len(items)} parallel items compared"
    headers = ["Option", "What it is"]
    rows = [[_cap(n), _cap(" ".join(p.split()[:16]))] for n, p in items]
    return "COMPARE_TABLE", "comparison", 0.82, {"headers": headers, "rows": rows}, f"{len(items)} parallel items listed side by side"


_GLOSS_TITLE = re.compile(r"key terms?|glossary|terminology|vocabulary|key concepts?|definitions?|important terms", re.I)
_GLOSS_SENT = re.compile(r"^(?:(?:A|An|The)\s+)?([A-Z][\w'’()/ -]{1,42}?)\s+(?:is|are|means|refers to|denotes|states that|describes)\s+(?:(?:a|an|the)\s+)?(.+)$")


def det_glossary(title: str, sents: List[str]) -> Det:
    """Term → meaning sentences ("Equilibrium is the state where…", "A catalyst is a substance that…") become definition cards."""
    pairs = []
    for s in sents:
        m = _GLOSS_SENT.match(_strip_end(s))
        if m and len(m.group(1).split()) <= 5:
            pairs.append((m.group(1).strip(), _strip_end(m.group(2))))
    if len(pairs) < 3 or len(pairs) < 0.75 * len(sents):
        return None
    if sum(1 for s in sents if re.search(r"\d", s)) >= 2:       # "Everest is 8,849 metres high" is a measurement, not a definition
        return None
    if not _GLOSS_TITLE.search(title) and len(pairs) < 4:
        return None
    return "LIST_STRUCTURED", "cards", 0.9, {"cards": [{"heading": _cap(t), "body": _cap(d)} for t, d in pairs[:8]]}, f"{len(pairs)} terms with their meanings"


def det_outline(title: str, outline: Optional[List[Dict[str, Any]]]) -> Det:
    """Nested bullets (a slide deck's own hierarchy) become grouped cards: each parent is a card heading, its children the card's items;
    childless siblings collapse into one row of chips. Nothing is dropped, the nesting is the layout."""
    items = [o for o in (outline or []) if str(o.get("text", "")).strip()]
    if len(items) < 4 or not any(int(o.get("level", 0)) > 0 for o in items):
        return None

    def split_level(level: int, rows: List[Dict[str, Any]]):
        """[(heading, [children rows])] for items at ``level``; childless ones have an empty list."""
        groups, cur = [], None
        for o in rows:
            lv = int(o.get("level", 0))
            if lv == level:
                cur = (str(o["text"]).strip(), [])
                groups.append(cur)
            elif lv > level and cur is not None:
                cur[1].append(o)
        return groups

    lead = ""
    rows = items
    level = min(int(o.get("level", 0)) for o in rows)
    top = split_level(level, rows)
    if len(top) == 1 and top[0][1]:                         # one header with everything under it: "Following are the parts of speech:"
        lead = top[0][0].rstrip(":").strip()
        rows = top[0][1]
        level = min(int(o.get("level", 0)) for o in rows)
        top = split_level(level, rows)
    elif len(top) >= 2:
        pre = [o for o in rows if int(o.get("level", 0)) == level][:0]
    with_kids = [(h, k) for h, k in top if k]
    bare_all = [h for h, k in top if not k]
    if len(with_kids) < 2 and not (with_kids and len(bare_all) >= 3):
        return None
    first_kid_pos = next((i for i, (h, k) in enumerate(top) if k), 0)
    pre = [h for h, k in top[:first_kid_pos] if not k]                  # statements that introduce the groups
    chips = [h.rstrip(":").strip() for h, k in top if not k and h not in pre and len(h.split()) <= 5][:12]
    post = [h for h, k in top if not k and h not in pre and len(h.split()) > 5][:2]
    groups = []
    for h, kids in with_kids[:6]:
        sub_level = min(int(o.get("level", 0)) for o in kids)
        texts = []
        for o in kids:
            t = str(o["text"]).strip()
            texts.append(("– " + t) if int(o.get("level", 0)) > sub_level else t)
        groups.append({"heading": _cap(h.rstrip(":").strip()), "items": texts[:8]})
    data: Dict[str, Any] = {"groups": groups, "chips": [_cap(c) for c in chips]}
    leads = ([lead] if lead else []) + pre[:2] + post
    if leads:
        data["lead"] = _cap(leads[0].rstrip(":").strip())
        if len(leads) > 1:
            data["lead_more"] = [_cap(x) for x in leads[1:3]]
    return "OUTLINE", "groups", 0.8 if len(groups) >= 2 else 0.74, data, f"{len(groups)} groups of nested points (the deck's own hierarchy)"


_AGENDA_TITLE = re.compile(r"^\s*(?:content|contents|agenda|outline|syllabus|topics|table of contents|what we(?:'ll| will) cover|today(?:'s)? (?:topics|plan)|plan|overview of (?:the )?(?:module|unit|lecture|session))\s*:?\s*$", re.I)


def det_agenda(title: str, sents: List[str], outline: Optional[List[Dict[str, Any]]]) -> Det:
    """A "Content / Agenda / Outline" slide: the list of topics becomes a numbered roadmap."""
    if not _AGENDA_TITLE.match(title or ""):
        return None
    items = [str(o["text"]).strip() for o in (outline or []) if int(o.get("level", 0)) == 0] or [_strip_end(x) for x in sents]
    items = [re.sub(r"^[➔→•\-\s]+", "", it) for it in items if it.strip()]
    if len(items) == 1:                                       # one line that holds the whole list ("A ➔ B ➔ C")
        parts = [p.strip(" .;,") for p in re.split(r"\s*[➔→>]+\s*|\s*;\s*", items[0]) if p.strip(" .;,")]
        items = parts if len(parts) >= 3 else items
    if not (3 <= len(items) <= 12):
        return None
    return "PROCESS_LINEAR", "agenda", 0.92, {"stages": [{"label": _cap(i[:48]), "detail": ""} for i in items[:10]], "agenda": True}, f"an agenda of {len(items)} topics"


def det_pros_cons(title: str, sents: List[str]) -> Det:
    blob = " ".join(sents)
    one_sided = re.search(r"\b(?:disadvantages?|limitations?|challenges?|drawbacks?|demerits?)\b", title, re.I) and not re.search(
        r"(?<!dis)\badvantages?\b|\bbenefits?\b|\bmerits?\b|\bpros\b", title, re.I)
    if one_sided:                        # a slide only about drawbacks is a list of drawbacks, not a two-sided comparison
        return None
    labelled_a = re.search(r"advantages?\s*[:\-]\s*(.+?)(?=disadvantages?\s*[:\-]|drawbacks?\s*[:\-]|cons?\s*[:\-]|$)", blob, re.I | re.S)
    labelled_d = re.search(r"(?:disadvantages?|drawbacks?|cons?)\s*[:\-]\s*(.+)$", blob, re.I | re.S)
    pros: List[str] = []
    cons: List[str] = []
    if labelled_a and labelled_d:
        def items(t: str) -> List[str]:
            t = re.split(r"\.\s+(?=[A-Z])", t.strip())  # sentences
            out: List[str] = []
            for x in t:
                out += [p.strip(" .") for p in re.split(r",\s*(?:and\s+)?|\s+and\s+(?=[a-z]{3,}\s)", x) if len(p.strip(" .").split()) >= 2]
            return [_cap(p) for p in out]
        pros, cons = items(labelled_a.group(1)), items(labelled_d.group(1))
    elif (_con_marker_index(sents) is not None and 1 <= _con_marker_index(sents) <= len(sents) - 1
          and re.search(r"advantage|disadvantage|benefit|drawback|downside|upside|\bpros?\b|\bcons?\b|strengths?|weakness|trade-?off|merits?|good and bad|positive|negative", title + " " + blob, re.I)):
        k = _con_marker_index(sents)
        pros = [_cap(_strip_end(_LEAD_CUE.sub("", x))) for x in sents[:k]]
        cons = [_cap(_strip_end(_LEAD_CUE.sub("", x))) for x in sents[k:]]
        if len(sents) < 3:
            return None
    else:
        # without "advantages / drawbacks" labels the claim needs the vocabulary in the title or the text
        if not re.search(r"advantage|disadvantage|benefit|drawback|downside|upside|\bpros?\b|\bcons?\b|strengths?|weakness|trade-?off|merits?", title + " " + blob, re.I):
            return None
        mode = "pro"
        for s in sents:
            has_pro, has_con = bool(_PRO.search(s)), bool(_CON.search(s))
            if re.search(r"^(?:however|but|on the other hand|in contrast)\b|disadvantage|drawback|downside|\bcons?\b", s, re.I):
                mode = "con"
            elif re.search(r"advantage|benefit|\bpros?\b|upside", s, re.I):
                mode = "pro"
            side = mode
            if has_con and not has_pro:
                side = "con"
            elif has_pro and not has_con:
                side = "pro"
            (pros if side == "pro" else cons).append(_cap(_strip_end(_LEAD_CUE.sub("", s))))
        # need genuine signal on both sides
        if sum(1 for s in sents if _PRO.search(s)) < 1 or sum(1 for s in sents if _CON.search(s)) < 2:
            return None
    if len(pros) < 1 or len(cons) < 1 or len(pros) + len(cons) < 3:
        return None
    return "COMPARE_VISUAL", "pros_cons", 0.84, {"pros": pros[:6], "cons": cons[:6]}, "advantages vs drawbacks of one thing"


def _subjects_from_title(title: str) -> Optional[Tuple[str, str]]:
    m = re.split(r"\s+(?:vs\.?|versus|compared (?:to|with)|and|or|v)\s+", title.strip(), maxsplit=1, flags=re.I)
    if len(m) != 2:
        return None
    a, b = m[0].strip(), m[1].strip()
    return (a.split()[0], b.split()[0]) if a and b else None


def det_compare(title: str, sents: List[str]) -> Det:
    subj = _subjects_from_title(title)
    blob = " ".join(sents)
    if not subj:
        m = re.search(r"\b([A-Z][\w+#.-]*(?: [A-Z][\w+#.-]*)?)\s+(?:vs\.?|versus)\s+([A-Z][\w+#.-]*(?: [A-Z][\w+#.-]*)?)", blob)
        subj = (m.group(1), m.group(2)) if m else None
    if not subj:
        return None
    a, b = subj
    pa = re.compile(rf"(?<![\w-]){re.escape(a)}(?![\w-])", re.I)     # not inside "bias-variance"
    pb = re.compile(rf"(?<![\w-]){re.escape(b)}(?![\w-])", re.I)
    left: List[str] = []
    right: List[str] = []

    def clean(x: str, subj_re) -> str:
        x = _LEAD_CUE.sub("", x)
        x = re.sub(r"^(?:while|whereas|but|and|,|;)\s+", "", x.strip(" ,;"), flags=re.I)
        if subj_re.match(x):                         # drop the subject only when it opens the clause ("Bias is…"), never mid-sentence
            x = subj_re.sub("", x, count=1).strip(" ,;")
            x = re.sub(r"^(?:is|are|was|were|means|refers to)\s+", "", x, flags=re.I)
        x = re.sub(r"[,;]?\s*\b(?:while|whereas|but|and)\s*$", "", x, flags=re.I).strip(" ,;")
        x = re.sub(r"^(?:learning|models?|databases?|systems?|methods?|approach(?:es)?)\b\s*", "", x, flags=re.I)
        return _cap(_strip_end(x))

    for s in sents:
        ma, mb = pa.search(s), pb.search(s)
        if ma and mb:
            first, second = (ma, mb) if ma.start() < mb.start() else (mb, ma)
            l, r = s[:second.start()], s[second.start():]
            if first is ma:
                left.append(clean(l, pa)); right.append(clean(r, pb))
            else:
                right.append(clean(l, pb)); left.append(clean(r, pa))
        elif ma:
            left.append(clean(s, pa))
        elif mb:
            right.append(clean(s, pb))
    left = [x for x in left if x]
    right = [x for x in right if x]
    n = min(len(left), len(right))
    if n < 2:
        return None
    rows = [[left[i], right[i]] for i in range(n)]
    rows += [[left[i], ""] for i in range(n, len(left))] + [["", right[i]] for i in range(n, len(right))]
    return "COMPARE_TABLE", "comparison", 0.88, {"headers": [_cap(a), _cap(b)], "rows": rows[:7]}, f"{a} compared with {b}"


def det_matrix(title: str, sents: List[str]) -> Det:
    blob = " ".join(sents)
    if not re.search(r"\b(axes|axis|matrix|quadrant|2\s?x\s?2)\b", blob + title, re.I):
        return None
    m = re.search(r"axes?:?\s*([\w ]+?)\s+and\s+([\w ]+?)(?:\.|,|$)", blob, re.I)
    quads = []
    for s in sents:
        mm = re.match(r"^(.*?\b(?:and|but|not|neither)\b.*?)\s+(?:tasks|items|things|ideas|projects|cases)?\s*(?:are|is|should be)\s+(.+?)\.?$", s, re.I)
        if mm and not re.search(r"axes|axis", s, re.I):
            quads.append({"title": _cap(re.sub(r"\s+(tasks|items|things|ideas|projects|cases)$", "", mm.group(1).strip(), flags=re.I)),
                          "items": [_cap(_strip_end(mm.group(2)))]})
    if len(quads) < 3:
        return None
    x = [_cap(m.group(1).strip()), _cap(m.group(2).strip())] if m else ["Low", "High"]
    return "MATRIX_GRID", "quadrant_2x2", 0.93, {"quadrants": quads[:4], "x_axis": ["Not " + x[0].lower(), x[0]] if m else x,
                                                  "y_axis": ["Not " + x[1].lower(), x[1]] if m else x}, "two independent axes"


_LEVEL_WORD = re.compile(r"\b(layers?|levels?|tiers?|stages? of|base|foundation|beneath|below|above|top|apex|outer|inner|deepest|hierarch\w+)\b", re.I)


def _entity(s: str) -> Tuple[str, str]:
    m = re.search(r"\b(?:lies|lie|comes?|sits?|follows?|forms?|is found|rests?)\s+(?:the\s+|a\s+|an\s+)?([A-Za-z\- ]{3,28}?)(?=[,.;]|\s+(?:which|that|is|are|and)\b)", s)
    if m and re.match(r"^(?:beneath|below|above|under|inside|next|then|finally|at)\b", s, re.I):
        return _cap(m.group(1).strip()), _strip_end(s)
    m = re.match(r"^(?:The|A|An)?\s*([A-Za-z\-]+(?: [A-Za-z\-]+)?)\s+(?:is|are|was|were|form|forms|has|have|come|comes|include|includes)\b", s)
    if m:
        return _cap(m.group(1).strip()), _strip_end(s)
    m = re.match(r"^(?:Physiological|[A-Z][a-z]+)\s+needs?\b", s)
    if m:
        return _cap(m.group(0)), _strip_end(s)
    return short_label(s, 3), _strip_end(s)


def det_layers(title: str, sents: List[str]) -> Det:
    blob = " ".join(sents) + " " + title
    if len(_LEVEL_WORD.findall(blob)) < 2:
        return None
    ents = [(a, d) for a, d in (_entity(s) for s in sents[1:] if len(s.split()) >= 4)] if len(sents) > 3 else []
    if len(ents) < 3:
        ents = [(a, d) for a, d in (_entity(s) for s in sents if len(s.split()) >= 4)]
    # ordered build-up like Maslow: "...X form the base. Y build on them. Then come ..."
    if len(ents) < 3:
        return None
    seen = set()
    levels = []
    for a, d in ents[:6]:
        if a.lower() in seen:
            continue
        seen.add(a.lower())
        levels.append({"label": a, "detail": d})
    if len(levels) < 3:
        return None
    return "LAYERS", "stack", 0.84, {"levels": levels}, f"{len(levels)} nested / stacked levels"


_STAGE_VERBS = r"(?:became|reached|received|signed|got|made|completed|converted(?: to| into)?|moved to|turned into|passed|attended|booked|joined|enrolled(?: in)?|were|was|are)"


def _stage_label(sentence: str, m: "re.Match") -> str:
    """The noun beside a count: "8,000 leads" → Leads; "1,400 reached a demo" → Demo; "…generated 8,000 leads" → Leads."""
    after = sentence[m.end():]
    after = re.sub(r"^\s*(?:of\s+(?:these|them|those)\s*,?\s*)?", "", after)
    v = re.match(r"\s*" + _STAGE_VERBS + r"\s+(?:a|an|the|their|its)?\s*([A-Za-z][\w' -]{1,40})", after, re.I)
    words = (v.group(1) if v else re.sub(r"^\s*(?:a|an|the)\s+", "", after.strip(" ,;")) )
    words = re.split(r"[,;.]|\band\b|\bwhile\b|\bbut\b", words)[0].split()
    return _cap(" ".join(words[:3])) if words else ""


def det_funnel(title: str, sents: List[str]) -> Det:
    vals = []
    for s in sents:
        s_clean = _REF_NUM.sub(lambda mm: " " * len(mm.group(0)), s)
        for m in _NUM_RE.finditer(s_clean):
            tok = m.group(0).strip().rstrip(",. ")
            v = _to_float(tok)
            if v is None or (re.fullmatch(r"\d{4}", tok) and _YEAR_RE.fullmatch(tok)):
                continue
            label = _stage_label(s_clean, m)
            if not label:
                label = short_label(re.sub(r"^\s*(?:the|a|an)\s+", "", _strip_end(s.replace(tok, "", 1)), flags=re.I), 5)
            vals.append((v, label, _strip_end(s)))
    steep = vals and vals[0][0] > vals[-1][0] * 4
    cue = bool(re.search(r"funnel|pipeline|conversion|stages|admission|hiring|recruit|sales", title, re.I))
    if len(vals) >= 3 and all(vals[i][0] >= vals[i + 1][0] for i in range(len(vals) - 1)) and (steep or (cue and vals[0][0] > vals[-1][0] * 1.5)):
        return "FUNNEL", "funnel", 0.86, {"stages": [{"label": l, "value": _fmt(v), "detail": d} for v, l, d in vals[:6]]}, "a narrowing sequence of counts"
    return None


def _fmt(v: float) -> str:
    if v >= 1e9:
        return f"{v / 1e9:.1f}B".replace(".0B", "B")
    if v >= 1e6:
        return f"{v / 1e6:.1f}M".replace(".0M", "M")
    if v >= 1e4:
        return f"{v / 1e3:.0f}K"
    return f"{v:,.0f}" if float(v).is_integer() else f"{v:g}"


def _subject_before_verb(s: str) -> str:
    s = _LEAD_CUE.sub("", s)
    m = _VERBISH.search(s)
    head = s[:m.start()] if m else re.split(_NUM, s)[0]
    head = re.sub(r"^(?:the|a|an)\s+", "", head.strip(), flags=re.I)
    return _cap(head.strip(" ,;")[:40])


_VERBS_TAIL = {"generated", "provided", "reached", "totalled", "totaled", "was", "were", "is", "are", "had", "has", "contributed", "earned", "made",
               "sold", "scored", "got", "gets", "recorded", "posted", "delivered", "brought", "produced", "came", "stood", "at", "of", "with", "for"}


def pretty_value(tok: str) -> str:
    """"41 percent" → "41%"; amounts keep their words ("$14 million")."""
    return re.sub(r"\s*percent\b", "%", tok.strip(), flags=re.I)


def _fmt_of(tok: str) -> str:
    """Number-format hint for a figure as written: "$5.6 million" → "$|M", "62 percent" → "|%"."""
    t = tok.lower()
    cur = next((c for c in "$₹€£" if c in t), "")
    mag = {"trillion": "T", "billion": "B", "bn": "B", "million": "M", "mn": "M", "thousand": "K", "k": "K"}
    m = re.search(r"(trillion|billion|million|thousand|bn|mn|k)\b", t)
    suffix = "%" if ("%" in t or "percent" in t) else (mag[m.group(1)] if m else "")
    return f"{cur}|{suffix}"


def _enumerated_pairs(sentence: str) -> List[Tuple[str, float, str]]:
    """"North America $5.6 million, Europe $3.9 million and Asia $2.1 million" → [(label, value, unit)], or [] if not that shape."""
    parts = [p.strip() for p in re.split(r",\s*(?:and\s+)?|\s+and\s+(?=[A-Za-z][\w ]{0,30}?\s+\W?\d)", _strip_end(sentence)) if p.strip()]
    out: List[Tuple[str, float, str]] = []
    for seg in parts:
        nums = _numbers(seg)
        if len(nums) != 1 or _to_float(nums[0]) is None:
            return []
        m = _NUM_RE.search(seg)
        before = seg[:m.start()] if m else seg
        toks = re.findall(r"[\w'’+#./&-]+", before)
        while toks and toks[-1].lower() in _VERBS_TAIL:
            toks.pop()
        while toks and toks[0].lower() in {"the", "a", "an", "and", "while", "whereas", "but"}:
            toks.pop(0)
        label = " ".join(toks[-4:])
        if not label:
            return []
        tok = nums[0].lower()
        unit = "pct" if ("%" in tok or "percent" in tok) else "cur" if re.search(r"[$₹€£]", tok) else (re.search(r"(trillion|billion|million|thousand|bn|mn|k)\b", tok) or [None, "plain"])[1]
        raw = float(re.search(r"\d[\d,]*(?:\.\d+)?", tok).group(0).replace(",", ""))     # keep the figure as written: 5.6, not 5,600,000
        out.append((_cap(label), raw, unit + "|" + _fmt_of(nums[0])))
    return out if len(out) >= 3 and len({o[0].lower() for o in out}) == len(out) else []


def det_chart(title: str, sents: List[str]) -> Det:
    blob = " ".join(sents)
    # one sentence listing label/value pairs ("A 62 percent, B 24 percent and C 14 percent")
    for s_ in sents:
        pairs_ = _enumerated_pairs(s_)
        if pairs_:
            units = {u.split("|")[0] for _, _, u in pairs_}
            fmt = pairs_[0][2].split("|", 1)[1]
            prefix, _, suffix = fmt.partition("|")
            meta = {"fmt": {"prefix": prefix, "suffix": suffix}}
            if units == {"pct"} and 95 <= sum(v for _, v, _ in pairs_) <= 105:
                return "CHART_PART_TO_WHOLE", "pie", 0.9, {"points": [{"label": l, "value": v} for l, v, _ in pairs_[:8]], **meta}, "shares listed in one sentence that sum to ~100%"
            if len(units) == 1:
                return "CHART_CATEGORICAL", "bar", 0.86, {"points": [{"label": l, "value": v} for l, v, _ in pairs_[:8]], **meta}, "one quantity listed across categories"
    # percentage shares of a whole
    pct = []
    for s in sents:
        m = re.search(r"(\d{1,3}(?:\.\d+)?)\s?(?:%|percent)", s)
        if m:
            pct.append((_subject_before_verb(s) or short_label(s, 3), float(m.group(1))))
    if len(pct) >= 3 and 95 <= sum(v for _, v in pct) <= 105:
        return "CHART_PART_TO_WHOLE", "pie", 0.9, {"points": [{"label": l, "value": v} for l, v in pct[:8]]}, "shares that sum to ~100%"
    # "value in PERIOD" pairs → trend
    pairs = re.findall(rf"({_NUM})\s*(?:[A-Za-z]+\s+){{0,2}}in\s+((?:Q[1-4](?:\s+\d{{4}})?)|(?:{_MONTH}(?:\s+\d{{4}})?)|(?:19|20)\d{{2}})", blob, re.I)
    if len(pairs) >= 3:
        pts = [{"label": p[1].strip(), "value": _to_float(p[0])} for p in pairs if _to_float(p[0]) is not None]
        if len(pts) >= 3:
            return "CHART_TREND", "line", 0.88, {"points": pts[:10]}, "a value across ordered periods"
    # label → value per sentence (only when every figure shares one unit — otherwise they are separate statistics)
    def _unit(tok: str) -> str:
        t = tok.lower()
        if "%" in t or "percent" in t:
            return "pct"
        if re.search(r"[$₹€£]", t):
            return "cur"
        m = re.search(r"(trillion|billion|million|thousand|bn|mn|k)\b", t)
        return m.group(1) if m else "plain"

    lab = []
    for s in sents:
        nums = _numbers(s)
        if len(nums) == 1 and _to_float(nums[0]) is not None:
            subj = _subject_before_verb(s)
            if subj and len(subj.split()) <= 4:
                lab.append((subj, _to_float(nums[0]), _unit(nums[0])))
    if len(lab) >= 3 and len({l for l, _, _ in lab}) == len(lab) and len({u for _, _, u in lab}) == 1:
        lab = [(l, v) for l, v, _ in lab]
        return "CHART_CATEGORICAL", "bar", 0.84, {"points": [{"label": l, "value": v} for l, v in lab[:8]]}, "one quantity compared across categories"
    return None


_UNITS = {"seconds", "second", "secs", "sec", "minutes", "minute", "mins", "hours", "hour", "days", "day", "weeks", "week", "months", "month",
          "years", "year", "ms", "milliseconds", "kg", "km", "m", "cm", "mm", "mb", "gb", "kb", "tb", "gw", "mw", "kw", "kwh", "hz", "mhz", "ghz",
          "users", "people", "students", "patients", "countries", "cities", "points", "degrees", "tons", "tonnes", "miles", "litres", "liters"}
_LABEL_STOP = {"a", "an", "the", "and", "or", "but", "to", "from", "that", "which", "while", "in", "on", "at", "for", "with", "by", "than", "as",
               "is", "are", "was", "were", "be", "of", "about", "around", "roughly", "approximately", "nearly", "almost", "over", "under", "reached",
               "grew", "fell", "rose", "added", "reduced", "increased", "decreased", "pass", "passes", "total", "totalling", "totaling", "only", "just", "up", "down"}


def _words_after(text: str, limit: int = 4) -> List[str]:
    out: List[str] = []
    for tok in re.findall(r"[\w'’+#./-]+|[,;:.()]", text):
        if tok in ",;:.()" or tok.lower() in _LABEL_STOP:
            break
        out.append(tok)
        if len(out) >= limit:
            break
    return out


def _words_before(text: str, limit: int = 4) -> List[str]:
    toks = re.findall(r"[\w'’+#./-]+|[,;:.()]", text)
    while toks and toks[-1].lower() in _LABEL_STOP:          # "from about" / "to"
        toks.pop()
    out: List[str] = []
    for tok in reversed(toks):
        if tok in ",;:.()" or re.search(r"\d", tok) or tok.lower() in _UNITS or tok.lower() in {"percent", "million", "billion", "thousand", "%"}:     # another figure ends the phrase
            break
        out.append(tok)
        if len(out) >= limit:
            break
    out.reverse()
    while out and out[0].lower() in _LABEL_STOP:
        out.pop(0)
    return out


def _local_stats(sentence: str) -> List[Tuple[str, str]]:
    """(value, label) per figure, where the label is the phrase *next to* the figure ("37" -> "backend checks"), not the sentence opening."""
    s = _REF_NUM.sub(lambda m: " " * len(m.group(0)), sentence)
    found: List[Tuple[str, str]] = []
    for m in _NUM_RE.finditer(s):
        tok = m.group(0).strip().rstrip(",. ")
        if not re.search(r"\d", tok) or (re.fullmatch(r"\d{4}", tok) and _YEAR_RE.fullmatch(tok)):
            continue
        after_txt = s[m.end():]
        value = tok
        unit = re.match(r"\s*([A-Za-z]+)", after_txt)
        if unit and unit.group(1).lower() in _UNITS and re.fullmatch(r"\d[\d,]*(?:\.\d+)?", tok):
            value = f"{tok} {unit.group(1).lower()}"
            after_txt = after_txt[unit.end():]
        after = _words_after(after_txt)
        before = _words_before(s[:m.start()])
        words = after if after else before
        label = _cap(" ".join(words)) if words else (found[-1][1] if found else short_label(s, 6))   # "from 12 to 2": same subject
        near = s[max(0, m.start() - 24):m.start()].lower()
        if re.search(r"%|percent", tok, re.I) and re.search(r"\b(?:up|grew|grow|rose|rise|increased?|growth|gain(?:ed)?)\b\s*$", near.strip()):
            subject = found[0][1].split(" ")[0] if found else (short_label(s, 2) or "Value")
            label = f"{_cap(subject)} growth"
        elif re.search(r"%|percent", tok, re.I) and re.search(r"\b(?:down|fell|fall|dropped?|declined?|decreased?|lost)\b\s*$", near.strip()):
            subject = found[0][1].split(" ")[0] if found else (short_label(s, 2) or "Value")
            label = f"{_cap(subject)} decline"
        found.append((value, label))
    # "from X to Y" with one shared label reads as before / after
    if len(found) == 2 and found[0][1] == found[1][1] and re.search(r"\bfrom\b.+\bto\b", s, re.I):
        found = [(found[0][0], found[0][1] + " (before)"), (found[1][0], found[1][1] + " (after)")]
    return found


def det_stats(title: str, sents: List[str]) -> Det:
    if sum(1 for s in sents if re.search(r"[A-Za-z0-9)]\s*=\s*[A-Za-z0-9(]", s)) >= 1:
        return None  # equations are not statistics
    # sentences that are really table rows (many bare numbers, pipes, marks/hours columns) are not statistics
    sents = [x for x in sents if len(_numbers(x)) <= 3 and "|" not in x and not re.search(r"\b(?:marks|term test|hrs?\.?|duration|credits?)\b.*\d.*\d.*\d", x, re.I)]
    if not sents:
        return None
    tiles = []
    for s in sents:
        nums = _numbers(s)
        local = _local_stats(s)
        # Several figures in one sentence ("5 tests, 37 checks and 29 flows") or a from-X-to-Y change: label each figure by
        # the phrase next to it. Otherwise the sentence itself is the better label ("Revenue grew year over year").
        if len(local) >= 3 or (len(local) == 2 and re.search(r"\bfrom\b.+\bto\b", s, re.I)):
            for k, (value, label) in enumerate(local[:4]):
                tiles.append({"value": pretty_value(value), "label": label, "detail": _strip_end(s) if k == 0 else ""})
            continue
        for k, n in enumerate(nums[:2]):
            ctx = s
            for m_ in nums:  # a label should not contain any figure
                ctx = ctx.replace(m_, " ", 1)
            ctx = _strip_end(ctx)
            ctx = re.sub(r"\b(?:to|from|by|of|at|reached|grew|fell|rose|added|is|was|are|were|has|have|had|over|than)\b\s*$", "", ctx.strip(), flags=re.I)
            label = short_label(re.sub(r"\s{2,}", " ", ctx), 6)
            if len(nums) >= 2 and len(local) == len(nums) and k < len(local):
                # two figures in one sentence would share one label ("The company added new customers" twice): use the phrase beside each
                label = local[k][1] if (k > 0 or any(local[j][1] != local[0][1] for j in range(1, len(local)))) else label
            tiles.append({"value": pretty_value(n), "label": label, "detail": _strip_end(s) if k == 0 else ""})
    # de-duplicate by value
    seen, uniq = set(), []
    for t in tiles:
        if t["value"] in seen:
            continue
        seen.add(t["value"])
        uniq.append(t)
    if not uniq:
        return None
    n_words = sum(len(s.split()) for s in sents)
    with_num = sum(1 for s in sents if _numbers(s))
    if with_num / max(1, len(sents)) < (0.6 if n_words >= 45 else 0.5) and n_words >= 30:
        return None  # a number in passing is not a statistic slide
    if len(uniq) >= 3 or (len(uniq) >= 2 and n_words < 60) or (len(uniq) >= 1 and n_words < 30):
        conf = 0.8 if len(uniq) >= 3 else 0.74
        return "STAT_TILES", "tiles", conf, {"tiles": uniq[:4], "context": [_strip_end(s) for s in sents[:3]]}, f"{len(uniq)} headline figures"
    return None


_DEF_CUE = re.compile(r"\b(is defined as|refers to|is a measure of|is a term|is known as|means|denotes|is the (?:process|study|science|ability|measure|degree)(?: of| by which)|is a (?:type|kind|form|method|technique|set|branch|subfield|field|process|general))\b", re.I)
_FORMULA = re.compile(r"(?<![\w])((?:[A-Za-z][A-Za-z0-9_]{0,3}|[A-Za-z]\([a-z]\))\s*=\s*[-+\w().*/^\s×÷∑Σ]+?(?:\([^)]*\))?[\w)]*)(?=[.;,]\s|[.;,]?$)")


_CLOSE = {"{": "}", "[": "]", "(": ")"}


def _balanced(s: str) -> bool:
    return all(s.count(o) == s.count(c) for o, c in _CLOSE.items())


def _formula(text: str) -> str:
    m = re.search(r"\b((?:[A-Z]|[A-Za-z]{1,3})\s*=\s*[^.;\n]{2,60})", text)
    if m:
        lit = re.match(r"(?:[A-Z]|[A-Za-z]{1,3})\s*=\s*([{\[(])", text[m.start(1):])
        if lit:                                                  # "V = {fish, smoked, line}": the whole set, never "V = fish"
            end = text.find(_CLOSE[lit.group(1)], m.start(1) + lit.end())
            whole = text[m.start(1):end + 1] if end > 0 else ""
            return re.sub(r"\s+", " ", whole) if whole and len(whole) <= 140 and _balanced(whole) else ""
        f = re.split(r"\s+(?:gives|is|are|where|which|and|so|for|when|represents?|denotes?|means|that|if)\b|,\s", m.group(1))[0]
        f = re.sub(r"\s+", " ", _strip_end(f))
        return f if _balanced(f) else ""
    m = re.search(r"\b([A-Z][a-z]+(?: [a-z]+)?)\s+equals\s+([a-z]+(?: [a-z]+)?)\s+(times|plus|minus|divided by|over)\s+([a-z]+(?: [a-z]+)?)", text)
    if m:
        op = {"times": "×", "plus": "+", "minus": "−", "divided by": "÷", "over": "÷"}[m.group(3)]
        return f"{m.group(1)} = {m.group(2)} {op} {m.group(4)}"
    m = re.search(r"\b([a-z]+(?: [a-z]+)?)\s+squared plus\s+([a-z]+(?: [a-z]+)?)\s+squared equals\s+([a-z]+(?: [a-z]+)?)\s+squared", text, re.I)
    if m:
        return f"{m.group(1)}² + {m.group(2)}² = {m.group(3)}²"
    return ""


def det_definition(title: str, sents: List[str]) -> Det:
    first = sents[0] if sents else ""
    law = re.search(r"\b(law|theorem|principle|rule|equation|formula|postulate|axiom|identity|inequality)\b", title, re.I)
    formula = _formula(" ".join(sents))
    title_def = bool(re.match(r"^\s*(?:what (?:is|are)|definition of|defining|meaning of|understanding)\b|\bdefined\b|\bdefinition\b", title, re.I)) and bool(re.search(r"\b(is|are|refers?|means)\b", first))
    if (_DEF_CUE.search(first) or title_def) and len(sents) <= 4:
        first_d = re.sub(r"^(?:In|On|At|For|As|Within|Under|According to)\s+[^,]{2,40},\s*", "", _strip_end(first))      # "In grammar, a part of speech is …"
        first_d = re.sub(r"^(?:A|An|The)\s+", "", first_d, flags=re.I)
        verb = r"\s+(?:is defined as|refers to|is a measure of|is known as|means|denotes|is)\s+"
        bare = re.sub(r"\s*\([^)]*\)", "", first_d)               # the term without its parenthetical asides; the meaning keeps them
        m = re.match(r"^(.{2,60}?)" + verb + r"(.+)$", bare, re.I)
        parts = re.split(verb, first_d, maxsplit=1, flags=re.I)
        term = _cap(m.group(1).strip(" ,;")) if m else short_label(first, 3)
        if term.lower() in {"it", "this", "that", "these", "those", "they", "he", "she", "we", "which"}:          # "It is the study of …": the title names the term
            term = _cap(re.sub(r"\s*\(\d+/\d+\)$", "", re.sub(r"^(?:what|why|how) (?:is|are)\s+(?:the\s+)?", "", title, flags=re.I)).strip()) or term
        meaning = _cap(parts[1]) if len(parts) == 2 and parts[1].strip() else (_cap(m.group(2)) if m else _strip_end(first))
        if formula:
            return "FORMULA_CALLOUT", "card", 0.86, {"term": term, "statement": _cap(_strip_end(first)), "formula": formula,
                                                     "notes": [_strip_end(s) for s in sents[1:]]}, "a definition with its formula"
        return "DEFINITION", "term", 0.85, {"term": term, "definition": meaning, "notes": [_strip_end(s) for s in sents[1:]]}, "a term being defined"
    if (law or formula) and len(sents) <= 5 and formula:
        return "FORMULA_CALLOUT", "card", 0.86, {"term": re.sub(r"\s+\(.*?\)", "", title).strip(), "statement": _cap(_strip_end(sents[0])),
                                                 "formula": formula, "notes": [_strip_end(s) for s in sents[1:]]}, "a law / theorem with a formula"
    if law and len(sents) <= 3:
        return "QUOTE", "statement", 0.78, {"text": _strip_end(sents[0]), "attribution": title}, "a principle stated once"
    return None


_CAUSE = re.compile(r"\b(leads? to|causes?|results? in|as a result|therefore|thus|which in turn|pushes?|raises?|drives?|triggers?|"
                    r"so that|consequently|because|due to|reduces?|increases?|breaks?|turns? into|then)\b", re.I)


def det_cause_effect(title: str, sents: List[str]) -> Det:
    cued = [s for s in sents if _CAUSE.search(s)]
    strong = [s for s in sents if re.search(r"\b(as a result|therefore|thus|leads? to|causes?|results? in|consequently|which in turn|so that)\b", s, re.I)]
    if (len(cued) < 2 and not strong) or len(sents) < 3 or len(sents) > 7:
        return None
    loop = bool(re.search(r"\b(again|in turn|repeat|loop|spiral|vicious|feedback)\b", " ".join(sents), re.I))
    nodes = [{"label": short_label(s, 5), "detail": _strip_end(_LEAD_CUE.sub("", s))} for s in sents[:6]]
    return "CAUSE_EFFECT", "loop" if loop else "chain", 0.76, {"nodes": nodes, "loop": loop}, "a chain of causes and effects"


def det_labelled(title: str, sents: List[str], raw: str) -> Det:
    items, seen = [], set()
    for ln in re.split(r"\n|(?<=[.!?])\s+", raw):
        m = re.match(r"^\s*(?:[-*•]\s*)?([A-Z][\w /&-]{1,32}?):\s+(.{8,})$", ln.strip())
        if m:
            key = (m.group(1).strip().lower(), re.sub(r"\W+", "", m.group(2).lower())[:60])
            if key in seen:  # the director passes the text and its bullets together
                continue
            seen.add(key)
            items.append({"heading": _cap(m.group(1)), "body": _strip_end(m.group(2))})
    if len(items) >= 3 and not re.match(r"(?i)^(advantages?|disadvantages?|pros?|cons?)$", items[0]["heading"]):
        return "LIST_STRUCTURED", "cards", 0.86, {"cards": items[:6]}, f"{len(items)} labelled pillars"
    return None


def det_venn(title: str, sents: List[str]) -> Det:
    blob = " ".join(sents)
    if not re.search(r"\b(both|shared|in common|overlap)\b", blob, re.I) or not re.search(r"\bonly\b", blob, re.I):
        return None
    items = [_strip_end(s) for s in sents]
    if len(items) < 3:
        return None
    return "SET_DIAGRAM", "venn2", 0.84, {"items": items[:8]}, "shared vs unique members"


_OUTCOMES = re.compile(r"^\s*(?:(?:learning|course|lecture|session|unit|module)\s+)?(?:outcomes?|objectives?|goals?|aims?)\b|"
                       r"^\s*by the end of (?:this|the) (?:lecture|session|class|unit|module)|^\s*you will (?:be able to|learn)", re.I)


def det_outcomes(title: str, sents: List[str], bullets: List[str]) -> Det:
    """"Learning outcomes" is a tick-list of what students will be able to do, each outcome in full. Drawn as layers
    it lost half of each line ("Compare common network")."""
    if not _OUTCOMES.search(title or ""):
        return None
    src = [b for b in (bullets or sents) if len(str(b).split()) >= 2]
    if len(src) < 2:
        return None
    return "CHECKLIST", "ticks", 0.97, {"items": [{"text": _strip_end(str(s))} for s in src[:8]]}, "the outcomes students will reach"


def det_checklist_or_points(title: str, sents: List[str], bullets: List[str]) -> Det:
    src = bullets if len(bullets) >= 3 else sents
    src = [s for s in src if len(s.split()) >= 2]
    if len(src) < 2:
        return None
    imperative = sum(1 for s in src if re.match(r"^(?:review|use|teach|practice|sleep|keep|avoid|make|ensure|check|always|never|try|start|stop|write|read|set|plan|build|test|drink|eat|take|run|add|remove|define|choose|ask|learn|focus)\b", s.strip(), re.I))
    if imperative >= max(3, int(len(src) * 0.6)):
        return "CHECKLIST", "ticks", 0.8, {"items": [{"text": _strip_end(s)} for s in src[:8]]}, "actionable tips"
    # Connected prose — long sentences that lean on each other ("however", "because", "for example") — reads best as
    # plain flowing text with its relationships marked, not as separate boxes. Boxes are for short parallel items.
    from learnova.visuals.discourse import analyze

    avg = sum(len(s.split()) for s in src) / len(src)
    linked = sum(1 for r in analyze(src) if r["rel"] != "none")
    if avg >= 13 or linked >= 2 or len(src) < 3:
        return det_prose(title, src)
    heads = [{"heading": heading_for(s), "body": _strip_end(s)} for s in src[:6]]
    return "KEY_POINTS", "grid" if len(heads) <= 6 else "list", 0.55, {"cards": heads}, "discrete key points (lossless cards)"


def prose_facts(sents: List[str]) -> List[Dict[str, str]]:
    """Up to three figures worth lifting out of running text for an "at a glance" rail: complexities, amounts, shares, durations."""
    out: List[Dict[str, str]] = []
    seen = set()
    blob = " ".join(sents)
    for m in re.finditer(r"\bO\(([^)]{1,14})\)", blob):
        value = "O(" + m.group(1).replace("^2", "²").replace("^3", "³") + ")"
        before = re.split(r"[.;!?]\s", blob[max(0, m.start() - 48):m.start()].lower())[-1]   # its own sentence only
        after = blob[m.end():m.end() + 36].lower()
        label, best = "Complexity", None
        pats = ((r"running time", "Running time"), (r"worst[- ]case", "Worst case"), (r"best[- ]case", "Best case"), (r"average", "Average time"),
                (r"extra (?:memory|space)", "Extra memory"), (r"\bspace\b|\bmemory\b", "Memory"), (r"\btime\b", "Time"), (r"\bsteps?\b", "Steps"))
        # the phrase nearest the value names it: in "Worst case: O(n^2), Best case: O(n)" O(n) is the best case
        for rank, (pat, name) in enumerate(pats):
            for h in re.finditer(pat, before):
                d = (len(before) - h.end(), rank)
                if best is None or d < best[0]:
                    best, label = (d, name), name
        if best is None:
            for rank, (pat, name) in enumerate(pats):
                h = re.search(pat, after)
                if h and (best is None or (h.start(), rank) < best[0]):
                    best, label = ((h.start(), rank), name), name
        if value not in seen:
            seen.add(value)
            out.append({"value": value, "label": label})
    for sent in sents:
        for value, label in _local_stats(sent):
            strong = bool(re.search(r"[%$₹€£]|percent|million|billion|thousand|trillion", value))     # "16 hour" or a bare "3" is not a headline figure
            ranged = bool(re.search(r"\d\s*(?:to|-|–)\s*$", sent[:max(0, sent.find(value.split()[0]))].rstrip() + " ")) or bool(re.search(re.escape(value.split()[0]) + r"\s*(?:to|-|–)\s*\d", sent))
            if value in seen or not strong or ranged or len(label.split()) > 4 or not label.strip():
                continue
            seen.add(value)
            out.append({"value": value, "label": label})
    return out[:3]


def det_prose(title: str, sents: List[str]) -> Det:
    """Narrative text: a lead sentence, then the rest as flowing prose with each sentence's relation to the previous one."""
    from learnova.visuals.discourse import analyze

    sents = [_strip_end(s) + "." if not re.search(r"[.!?:]$", _strip_end(s)) else s.strip() for s in sents if s.strip()]
    if not sents:
        return None
    rels = analyze(sents)
    body = [{"text": s, "rel": r["rel"], "cue": r["cue"]} for s, r in zip(sents[1:], rels[1:])]
    data: Dict[str, Any] = {"lead": sents[0], "body": body}
    facts = prose_facts(sents)
    if facts:
        data["facts"] = facts
    return "PROSE", "flow", 0.6, data, "connected explanation — kept as readable text, relationships marked" + (" (figures pulled into a side rail)" if facts else "")


_MATH_VERB = re.compile(r"^(?:expand|solve|simplify|multiply|factor(?:ise|ize)?|combine|substitute|divide|subtract|add|differentiate|integrate|evaluate|compute|calculate|check|rearrange|collect|cancel|square|take)\b", re.I)
_MATHY = re.compile(r"\d\s*[\^*/+\-=]\s*[\w(]|[a-z]\^\d|\)\s*\(|\d[a-z]\b")


def det_worked(title: str, sents: List[str]) -> Det:
    """A problem worked line by line: imperative maths verbs, each followed by an expression."""
    steps = [x for x in sents if _MATH_VERB.match(x.strip()) and _MATHY.search(x)]
    if len(steps) < 3:
        return None
    rows = []
    for x in steps[1:]:
        if ":" in x:
            reason, expr = x.split(":", 1)
            rows.append({"step": _strip_end(expr), "reason": _strip_end(reason)})
        else:
            rows.append({"step": _strip_end(x), "reason": ""})
    return "WORKED_EXAMPLE", "steps", 0.9, {"problem": _strip_end(steps[0]), "rows": rows[:10]}, "a problem worked step by step"


_REF_TITLE = re.compile(r"\b(references?|bibliography|text ?books?|reference books?|further reading|suggested reading|recommended reading|citations|sources)\b", re.I)


def det_references(title: str, text: str) -> Det:
    lines = [re.sub(r"^\s*(?:[-*•]|\d+[.)])\s*", "", l).strip() for l in re.split(r"\n+", text) if l.strip() and not l.strip().startswith("|")]
    if len(lines) == 1:
        lines = [x.strip() for x in re.split(r"(?<=\d{4})\.\s+(?=[A-Z])|(?<=\.)\s+(?=\d+\.\s)", lines[0]) if x.strip()]
    cites = sum(1 for l in lines if is_citation(l))
    if not lines or not (_REF_TITLE.search(title) and cites >= 1 or cites >= max(3, int(len(lines) * 0.6))):
        return None
    return "REFERENCES", "list", 0.93, {"items": [_strip_end(l) for l in lines[:12]]}, f"{len(lines)} references — shown compactly, not as content"


def det_table(title: str, text: str) -> Det:
    from learnova.parsers.pdf_tables import parse_table_block

    t = parse_table_block(text)
    if not t:
        return None
    rows = [r for r in t["rows"] if any(c.strip() for c in r)]
    if len(rows) < 1:
        return None
    return "COMPARE_TABLE", "table", 0.95, {"headers": t["headers"], "rows": rows[:8], "kind": "table", "total_rows": len(rows)}, \
        f"a {len(rows)}-row × {len(t['headers'])}-column table in the source — drawn as a real table"


def det_sections(title: str, text: str) -> Det:
    """Several short sibling subsections packed on one slide: each keeps its own heading, shown side by side."""
    parts = re.split(r"(?m)^###\s+", text)
    secs = []
    for chunk in parts[1:]:
        head, _, rest = chunk.partition("\n")
        sents = split_sentences(rest)
        if head.strip() and sents:
            secs.append({"title": head.strip(), "lead": sents[0], "body": sents[1:]})
    if len(secs) < 2:
        return None
    return "SECTIONS", "columns", 0.9, {"sections": secs[:3]}, f"{len(secs)} short subsections shown side by side"


def det_function(title: str, sents: List[str]) -> Det:
    blob = " ".join(sents)
    m = re.search(r"\b(?:y|f\(x\))\s*=\s*([-+*/^()\d.\sx]+?)(?=\s+(?:has|is|with|where|and|for|gives|so)\b|[.;,]|$)", blob)
    if not m or "x" not in m.group(1) or not re.search(r"\b(function|slope|intercept|graph|plot|curve|line|parabola|linear|quadratic)\b", blob, re.I):
        return None
    expr = re.sub(r"(\d)\s*x", r"\1*x", m.group(1).strip()).replace("^", "**").replace(" ", "")
    pts = []
    try:
        pts.append({"x": 0, "y": eval(expr, {"x": 0.0}), "label": "y-intercept"})  # noqa: S307 - digits/operators only
    except Exception:
        pass
    if re.search(r"[^-+*/().\dx]", expr.replace("**", "")):
        return None
    return "FUNCTION_PLOT", "curve", 0.88, {"expr": expr, "domain": [-5, 5], "key_points": pts}, "a function y = f(x) to plot"


# ─────────────────────────────────────────────────────────────────────────────
# Orchestration
# ─────────────────────────────────────────────────────────────────────────────
_STEM = {"FUNCTION_PLOT", "ALGORITHM_TRACE", "DATA_STRUCTURE", "WORKED_EXAMPLE", "GEOMETRY", "ML_VIZ", "CALCULUS_VIZ"}


def takeaway_for(family: str, d: Dict[str, Any]) -> str:
    """A one-line synthesis written from the visual's data ('' when the visual already says it all)."""
    try:
        if family in {"PROCESS_LINEAR", "PROCESS_CYCLIC"}:
            if d.get("agenda"):
                return ""                                       # a contents slide needs no synthesis
            st = d["stages"]; return f"{len(st)} steps — from “{st[0]['label']}” to “{st[-1]['label']}”" + (", then it repeats." if family.endswith("CYCLIC") else ".")
        if family == "TIMELINE":
            ev = d["events"]; return f"{len(ev)} milestones between {ev[0]['date']} and {ev[-1]['date']}."
        if family == "COMPARE_TABLE" and d.get("kind") == "table":
            return ""                                           # "4 rows · X 1, 5" says nothing; the table speaks for itself
        if family == "COMPARE_TABLE" and (len(d["headers"]) >= 3 or len(d["rows"]) >= 3):
            h = [x.lower() for x in d["headers"] if x]
            noun = h[0] if h[0].endswith("s") else h[0] + "s"
            crit = ", ".join(h[1:-1]) + (" and " if len(h) > 2 else "") + h[-1] if len(h) > 1 else ""
            return f"{len(d['rows'])} {noun} compared on {crit}."
        if family == "COMPARE_TABLE":
            h, r = d["headers"], d["rows"][0]; return f"Key difference — {h[0]}: {r[0]}  |  {h[1]}: {r[1]}"[:170]
        if family == "COMPARE_VISUAL":
            return f"{len(d['pros'])} advantages to weigh against {len(d['cons'])} trade-offs."
        if family == "STAT_TILES":
            t = d["tiles"][0]
            if re.search(r"(?:\b\w\s){3,}", str(t["label"])) or len(re.findall(r"[A-Za-z]{3,}", str(t["label"]))) < 2:
                return ""                                       # "3 — p a r t · w": a label we cannot read is no headline
            return f"Headline: {t['value']} — {t['label'].lower()}."
        if family in {"DEFINITION"}:
            return _strip_end(d["definition"]) + "."
        if family == "FORMULA_CALLOUT":
            return "" if re.search(r"[⇌→]", d["formula"]) else f"Remember: {d['formula']}"
        if family in {"LAYERS", "HIERARCHY_NEST"}:
            lv = d["levels"]; return f"{len(lv)} levels, from {lv[0]['label'].lower()} to {lv[-1]['label'].lower()}."
        if family == "CAUSE_EFFECT":
            return f"One trigger sets off a chain of {len(d['nodes'])} effects" + (" that feeds back on itself." if d.get("loop") else ".")
        if family == "FUNNEL":
            st = d["stages"]; return f"From {st[0]['value']} {st[0]['label'].lower()} down to {st[-1]['value']}."
        if family.startswith("CHART_") and d.get("points"):
            top = max(d["points"], key=lambda p: p["value"]); return f"Highest: {top['label']} ({top['value']:g})."
        if family == "SET_DIAGRAM":
            return "What the two sets share — and what is unique to each."
    except Exception:
        pass
    return ""


def _no_article(t: str) -> str:
    return re.sub(r"^(?:a|an|the)\s+", "", t.strip(), flags=re.I)


def dedupe_head_body(head: str, body: str) -> Tuple[str, str]:
    """When the body just repeats the heading's words at its start, keep the heading and the remainder only:
    ("A high pressure favours ammonia", "A high pressure favours ammonia because there are fewer…") → (heading, "because there are fewer…")."""
    head_core, body_na = _no_article(head), _no_article(body)
    hw = re.findall(r"[a-z0-9']+", head_core.lower())
    bw = body_na.split()
    if len(hw) >= 2 and len(bw) > len(hw):
        lead = re.findall(r"[a-z0-9']+", " ".join(bw[:len(hw) + 2]).lower())[:len(hw)]
        if lead == hw:
            rest = " ".join(bw[len(head_core.split()):]).lstrip(" ,;:-—")
            if len(rest.split()) >= 2:
                return head, rest
            return "", body                      # the heading is the sentence's own opening: show the sentence once, no heading
    return head, body


def _tidy_pairs(data: Dict[str, Any]) -> Dict[str, Any]:
    for key, hk, bk in (("stages", "label", "detail"), ("steps", "label", "detail"), ("nodes", "label", "detail"), ("cards", "heading", "body")):
        items = [it for it in data.get(key) or [] if isinstance(it, dict)]
        for it in items:
            if it.get(hk) and it.get(bk):
                orig_h, orig_b = str(it[hk]), str(it[bk])
                it[hk], it[bk] = dedupe_head_body(orig_h, orig_b)
                if not it[hk] and key != "cards":           # a flow step always keeps a heading: the whole short sentence, or the original pair
                    short = len(_no_article(orig_b).split()) <= 9
                    it[hk], it[bk] = (_cap(_no_article(orig_b).rstrip(".")), "") if short else (orig_h, orig_b)
        # cards where most headings only echo their sentence read better as plain sentences — one style for the whole slide
        if key == "cards" and items and sum(1 for it in items if not it.get(hk)) >= max(1, len(items) // 2):
            for it in items:
                if it.get(hk) and it.get(bk) and len(str(it[bk]).split()) <= 22:
                    it[bk] = f"{it[hk]} {it[bk]}".strip() if _no_article(str(it[bk])).lower().startswith(("and ", "or ")) is False and not str(it[bk])[:1].isupper() else it[bk]
                    it[hk] = ""
    return data


_ALGO_TITLE = re.compile(r"\b(algorithms?|pseudo-?code|procedure|routine|function\s+\w+\(|code)\b", re.I)
_CODE_LINE = re.compile(
    r"^(?:step\s*\d+\b|input\b|output\b|begin\b|end\b|for\b|for each\b|foreach\b|while\b|repeat\b|until\b|do\b|if\b|else\b|elif\b|"
    r"then\b|return\b|initiali[sz]e\b|init\b|set\b|update\b|compute\b|calculate\b|let\b|loop\b|break\b|continue\b|print\b|def\b|function\b|"
    r"procedure\b|call\b|swap\b|increment\b|decrement\b|append\b|push\b|pop\b|stop\b|exit\b|goto\b)|←|:=|==|\+=|-=|\w\s*\[[^\]]*\]\s*=|\)\s*[:{]\s*$|;\s*$",
    re.I)
_EQ_LINE = re.compile(r"^(?!.*</?[A-Za-z])[^.!?]{0,70}(?:=|≈|≤|≥|∝|→)[^.!?]{0,70}$")
_MATHCH = re.compile(r"[=+\-*/^Σ∑∂√θβαλσμ()\d]")


def _raw_lines(text: str) -> List[Tuple[int, str]]:
    """(indent level, line) for each non-empty line, with list markers removed and indentation kept."""
    out = []
    for raw in (text or "").split("\n"):
        if not raw.strip() or raw.strip().startswith("|") or raw.strip() == "[TABLE DATA]":
            continue
        lead = len(raw) - len(raw.lstrip(" \t"))
        line = re.sub(r"^\s*(?:[-*•▪◦]\s+|\d+[.)]\s+)", "", raw).strip()
        if line and (len(line) > 3 or "=" in line) and (re.search(r"[A-Za-z]", line) or "=" in line):   # chart ticks are not lines
            out.append((min(4, lead // 2), line))
    return out


_OPENS = re.compile(r"^(?:for|for each|foreach|while|repeat|if|else|elif|else if|loop|do|begin|function|procedure|def)\b|:\s*$|\bthen\s*$|\bdo\s*$|\{\s*$", re.I)
_CLOSES = re.compile(r"^(?:end\b|endif|endfor|endwhile|until\b|else\b|elif\b|else if\b|\})", re.I)


def _auto_indent(lines: List[str]) -> List[Tuple[int, str]]:
    """Indentation for pseudocode that lost it: a line after for/while/if/repeat… goes one level in, end/until/else come back out."""
    out, depth = [], 0
    for l in lines:
        if _CLOSES.match(l):
            depth = max(0, depth - 1)
        out.append((min(depth, 4), l))
        if _OPENS.search(l) and not re.search(r"\bend\b", l, re.I):
            depth += 1
    return out


def det_algorithm(title: str, text: str) -> Det:
    """Pseudocode or a run of equations is one artefact: it is shown whole, in a single panel, line by line with its indentation —
    never split into separate cards or numbered points, which breaks the reading of loops, branches and derivations."""
    seen: set = set()
    lines = []
    for d, l in _raw_lines(text):                      # the same line can arrive twice (slide text and its bullets)
        k = re.sub(r"\W+", "", l.lower())
        if k and k not in seen:
            seen.add(k)
            lines.append((d, l))
    if len(lines) < 3:
        return None
    n = len(lines)
    markup = sum(1 for _, l in lines if re.search(r"</?[A-Za-z][\w:-]*(?:\s[^<>]*)?/?>", l))
    if markup >= 2 and markup >= 0.5 * n:            # XML / HTML examples are code, shown verbatim, never as equations
        return ("ALGORITHM", "code", 0.9, {"label": "Markup example", "lines": [{"text": l, "indent": d} for d, l in lines[:18]]},
                f"{markup} of {n} lines are markup — shown verbatim as one block")
    def _is_code(l: str) -> bool:
        if not _CODE_LINE.search(l):
            return False
        sentence = l.rstrip().endswith((".", "!")) and len(l.split()) >= 7 and not re.search(r":=|←|==|[\[\]{}]|\w\(.*\)\s*$", l)
        return not sentence                         # "If α is too small, descent is slow." is prose, not pseudocode
    code = sum(1 for _, l in lines if _is_code(l))
    eq = sum(1 for _, l in lines if _EQ_LINE.match(l) and len(_MATHCH.findall(l)) >= 2 and len(l.split()) <= 14)
    titled = bool(_ALGO_TITLE.search(title or ""))
    if code >= 3 and (code >= 0.5 * n or (titled and code >= 0.34 * n)):
        if not any(d for d, _ in lines):
            lines = _auto_indent([l for _, l in lines])
        return ("ALGORITHM", "code", 0.93 if titled else 0.88,
                {"label": "Algorithm", "lines": [{"text": l, "indent": d} for d, l in lines[:18]]},
                f"{code} of {n} lines read as pseudocode — kept together as one algorithm")
    if eq >= 3 and eq >= 0.6 * n:
        eqs = [l for _, l in lines if _EQ_LINE.match(l) and len(_MATHCH.findall(l)) >= 2 and len(l.split()) <= 14]
        return ("ALGORITHM", "math", 0.9,
                {"label": "Equations", "lines": [{"text": l, "indent": 0} for l in eqs[:10]]},       # prose stays as notes
                f"{eq} of {n} lines are equations — shown together as one derivation")
    return None


def _dedupe_sents(sents: List[str]) -> List[str]:
    """Drop a sentence whose content words are mostly those of an earlier one (an expanded paragraph repeating the list)."""
    kept: List[str] = []
    seen: List[set] = []
    for s_ in sents:
        w = {x for x in re.findall(r"[a-z0-9]{3,}", s_.lower()) if x not in _STOP}
        if w and any(len(w & o) >= 0.75 * len(w) for o in seen):
            continue
        kept.append(s_)
        if w:
            seen.append(w)
    return kept


_QWORD = re.compile(r"^(?:q\s*\d*[.:)]\s*)?(?:what|which|why|how|who|when|where|explain|define|describe|differentiate|compare|"
                    r"list|state|name|give|is|are|does|do|can)\b", re.I)


def det_qa(title: str, text: str) -> Det:
    """Questions each followed by their answer (viva questions, FAQs, "Answer:" lines) become flip cards: the question on the
    front, the answer revealed on a click — retrieval practice instead of reading both at once."""
    t = re.sub(r"\s+", " ", text or "")
    qs = list(re.finditer(r"(?:(?<=^)|(?<=[.!?:]\s)|(?<=\s-\s))((?:Q\s*\d*[.:)]\s*)?(?:What|Which|Why|How|Who|When|Where|Explain|Define|"
                          r"Describe|Differentiate|Compare|List|State|Name|Give|Is|Are|Does|Do|Can)\b[^?]{3,200}\?)", t))
    pairs = []
    for k, m in enumerate(qs):
        end = qs[k + 1].start() if k + 1 < len(qs) else len(t)
        a = re.sub(r"^\s*(?:ans(?:wer)?\s*[:.\-]\s*)", "", t[m.end():end], flags=re.I).strip()
        q = re.sub(r"^Q\s*\d*[.:)]\s*", "", m.group(1)).strip()
        if 3 <= len(a.split()) <= 70 and 3 <= len(q.split()) <= 25:
            pairs.append({"heading": q, "body": _strip_end(a)})
    if len(pairs) < 2:
        return None
    return ("LIST_STRUCTURED", "qa", 0.92, {"cards": pairs[:6], "flip": True, "qa": True},
            f"{len(pairs)} questions with their answers — shown as flip cards (question first, answer on click)")


def _split_code(t: str) -> List[str]:
    """Statements of flattened code: split before keywords, assignments and after ';' — never inside a string literal."""
    cuts = [0]
    pat = re.compile(r";\s+|\s+(?=(?:import|from|def|print|for|while|if|elif|else|return|printf|scanf|plt\.|#)\b)|"
                     r"\s+(?=[A-Za-z_]\w*(?:\[[^\]]*\])?\s*=\s*[^=])")
    for m in pat.finditer(t):
        before = t[:m.start()]
        if before.count('"') % 2 == 0 and before.count("'") % 2 == 0 and before.count("(") <= before.count(")"):
            cuts.append(m.end())
    cuts.append(len(t))
    return [t[x:y].strip(" ;") for x, y in zip(cuts, cuts[1:]) if t[x:y].strip(" ;")]


_CODE_TOK = re.compile(r"\b(?:import\s+\w+|from\s+\w+\s+import|def\s+\w+\(|print\s*\(|return\b|np\.\w+|pd\.\w+|plt\.\w+|df\[|range\(|"
                       r"printf\s*\(|scanf\s*\(|#include|int\s+main|for\s*\(|while\s*\(|System\.out|console\.log|\w+\s*\+=)")


_LOG = re.compile(r"\b(epoch|iteration|iter|step)\s*(\d+)\s*[|:,]?\s*(cost|loss|error|mse|accuracy|acc)\s*[=:]\s*(-?[\d.]+(?:e[-+]?\d+)?)", re.I)


def det_series(title: str, text: str) -> Det:
    """A training log ("Epoch 100 | Cost = 1.2e8 …") is a curve, not a paragraph of numbers: shown as a trend chart."""
    pts = [(int(m.group(2)), float(m.group(4)), m.group(1), m.group(3)) for m in _LOG.finditer(text or "")]
    if len(pts) < 4:
        return None
    pts.sort()
    step = max(1, len(pts) // 9)
    keep = pts[::step][:9] + ([pts[-1]] if pts[::step][-1] != pts[-1] else [])
    x, y = pts[0][2].capitalize(), pts[0][3].capitalize()
    return ("CHART_TREND", "line", 0.95, {"points": [{"label": f"{x} {p[0]}", "value": round(p[1], 4)} for p in keep],
                                           "x_label": x, "y_label": y},
            f"{len(pts)} logged {y.lower()} values — drawn as a curve over {x.lower()}s")


def _explain_stmt(st: str) -> str:
    """A plain-words note for one statement (offline; covers the common Python and C forms)."""
    t = st.strip()
    rules = [
        (r"^import\s+([\w.]+)(?:\s+as\s+(\w+))?", lambda m: f"Load the {m.group(1)} library" + (f" (called {m.group(2)})" if m.group(2) else "")),
        (r"^from\s+([\w.]+)\s+import\s+(.+)", lambda m: f"Use {m.group(2)[:30]} from {m.group(1)}"),
        (r"^def\s+(\w+)\s*\(([^)]*)\)", lambda m: f"Define a function {m.group(1)}({m.group(2)[:24]})"),
        (r"^class\s+(\w+)", lambda m: f"Define a class {m.group(1)}"),
        (r"^for\s+(\w+)\s+in\s+(.+?):?$", lambda m: f"Repeat for each {m.group(1)} in {m.group(2)[:30]}"),
        (r"^for\s*\((.*)\)", lambda m: f"Loop: {m.group(1)[:40]}"),
        (r"^while\s*\(?(.+?)\)?:?$", lambda m: f"Keep repeating while {m.group(1)[:36]}"),
        (r"^if\s*\(?(.+?)\)?:?$", lambda m: f"Check whether {m.group(1)[:40]}"),
        (r"^return\s+(.+)", lambda m: f"Give back {m.group(1)[:36]}"),
        (r"^print\s*\((.*)\)", lambda m: "Show the result on screen"),
        (r"^printf\s*\(", lambda m: "Print a message"),
        (r"^scanf\s*\(", lambda m: "Read input from the user"),
        (r"^plt\.(\w+)", lambda m: {"plot": "Draw the line plot", "scatter": "Draw the data points", "show": "Display the figure",
                                    "xlabel": "Label the x-axis", "ylabel": "Label the y-axis", "title": "Give the plot a title",
                                    "legend": "Add the legend", "figure": "Start a new figure"}.get(m.group(1), f"Plot: {m.group(1)}")),
        (r"^([A-Za-z_]\w*(?:\[[^\]]*\])?)\s*=\s*np\.(mean|sum|sqrt|dot|array|zeros|ones|random\.\w+)\b",
         lambda m: f"{m.group(1)} ← {m.group(2).split('.')[-1]} of the data"),
        (r"^([A-Za-z_]\w*(?:\[[^\]]*\])?)\s*=\s*(?:pd\.)?read_csv\(", lambda m: f"Read the CSV data into {m.group(1)}"),
        (r"^([A-Za-z_]\w*(?:\[[^\]]*\])?)\s*=\s*(.+)", lambda m: f"Compute {m.group(1)} = {m.group(2)[:28]}"),
        (r"^([A-Za-z_]\w*)\s*\+=\s*(.+)", lambda m: f"Add {m.group(2)[:24]} to {m.group(1)}"),
    ]
    for pat, fn in rules:
        m = re.match(pat, t, re.I)
        if m:
            return fn(m)
    return ""


_OCR_SPLITS = [(r"\bimpor\s+t\b", "import"), (r"\bprin\s+t\b", "print"), (r"\bretur\s+n\b", "return"), (r"\brang\s+e\b", "range"),
               (r"\binpu\s+t\b", "input"), (r"\bfloa\s+t\b", "float"), (r"\bsu\s+m\b", "sum"), (r"\bmea\s+n\b", "mean"),
               (r"\b(np|pd|plt)\.\s+", r"\1."), (r"\s+\(\s*", "("), (r"\bdf\s+\[", "df["), (r"\ba\s+s\s+(np|pd|plt)\b", r"as \1"),
               (r"\bappen\s+d\b", "append"), (r"\bscatte\s+r\b", "scatter")]


def _ocr_code_fix(t: str) -> str:
    """OCR of a code screenshot splits keywords ("impor t numpy a s np", "np. su m"): join the common ones back."""
    for pat, rep in _OCR_SPLITS:
        t = re.sub(pat, rep, t)
    return t


_STMT = re.compile(r"^\s*(?:import|from|def|class|for|while|if|elif|else:|try:|except|with|return|print\(|plt\.|np\.|pd\.|df\b|sns\.)|"
                   r"^\s*[A-Za-z_][\w.]*(?:\[[^\]]*\])*(?:\s*,\s*[A-Za-z_]\w*)*\s*[+\-*/]?=\s*\S|^\s*[A-Za-z_][\w.]*\(.*\)\s*$")


def _code_from_lines(text: str) -> Det:
    """Code that already arrives one statement per line (a notebook cell): kept line for line, with its indentation;
    "Output: …" lines go to the console."""
    lines = [l.rstrip() for l in text.split("\n") if l.strip() and not l.strip().startswith("|") and l.strip() != "[TABLE DATA]"]
    code = [l for l in lines if not l.lstrip().startswith("Output:")]
    output = [l.strip()[len("Output:"):].strip() for l in lines if l.lstrip().startswith("Output:")]
    if len(code) < 2 or sum(1 for l in code if _STMT.match(l)) < max(2, 0.7 * len(code)):
        return None
    lang = "C" if re.search(r"printf|scanf|#include|int\s+main", text) else "Java" if "System.out" in text else "Python"
    shown = code[:14]
    notes = [{"line": i + 1, "text": n} for i, x in enumerate(shown) if (n := _explain_stmt(x))][:8]
    out = [o[:90] for o in output[:4]] + ([f"… {len(output) - 4} more lines"] if len(output) > 4 else [])
    def _ind(x: str) -> int:
        return (len(x) - len(x.lstrip())) // 4

    # indentation travels in the text as no-break spaces: both the PowerPoint and the web code panels keep them
    return ("ALGORITHM", "code", 0.95, {"label": f"{lang} code", "lines": [{"text": "\u00a0" * 4 * _ind(x) + x.strip()[:100], "indent": _ind(x)}
                                                                           for x in shown],
                                         "notes": notes, "output": out, "more": max(0, len(code) - len(shown))},
            f"{len(code)} lines of code — an editor panel with line notes and the output in a console")


def det_code(title: str, text: str) -> Det:
    """Program text (often flattened by PDF export or OCR) is shown as code: statements split back onto lines in an editor
    panel with line numbers, a "what it does" note per statement, and the program's printed output in a separate console."""
    if len(re.findall(r"(?im)^\s*[-•*]?\s*step\s*\d+\s*[:.)\-–]", text or "")) >= 3:
        return None          # numbered "Step 1: …" lines are an algorithm in words — steps, not an editor panel
    lined = _code_from_lines(text or "")
    if lined:
        return lined
    t = _ocr_code_fix(re.sub(r"\s+", " ", text or ""))
    hits = len(_CODE_TOK.findall(t))
    sym = len(re.findall(r"[=()\[\]{};]", t)) / max(1, len(t))
    if not ((hits >= 3 and sym >= 0.025) or (hits >= 2 and sym >= 0.045)):
        return None
    t = re.sub(r"\s*\|(?:\s*\|)+\s*", " ", t)                 # table-rule debris
    code, output = [], []
    pieces = []
    for x in _split_code(t):                                   # "beta1 = a / b 1 39343.0 36187.1 …": code, then printed numbers
        m = re.search(r"\s(?=(?:-?\d[\d.,]*\s+){3,})", x)
        pieces += [x[:m.start()], x[m.start():]] if m and m.start() > 3 else [x]
    for x in pieces:
        x = x.strip()
        if len(x) < 3:
            continue
        digits = sum(ch.isdigit() for ch in x) / max(1, len(x))
        if digits > 0.3 and not _CODE_TOK.search(x) and "(" not in x:
            output.append(x)                                   # printed numbers belong to the console, not the code
        else:
            code.append(x)
    if len(code) < 3:
        return None
    lang = "C" if re.search(r"printf|scanf|#include|int\s+main", t) else "Java" if "System.out" in t else "Python"
    shown = code[:14]
    notes = [{"line": i + 1, "text": n} for i, x in enumerate(shown) if (n := _explain_stmt(x))][:8]
    out = [o[:90] for o in output[:3]] + ([f"… {len(output) - 4} more lines …", output[-1][:90]] if len(output) > 4 else output[3:4])
    return ("ALGORITHM", "code", 0.94, {"label": f"{lang} code", "lines": [{"text": x if len(x) <= 100 else x[:99].rstrip() + "…", "indent": 0} for x in shown],
                                         "notes": notes, "output": out, "more": max(0, len(code) - len(shown))},
            f"{hits} programming statements — an editor panel with line notes and the output in a console")


def decide(title: str, text: str, bullets: Optional[List[str]] = None, vms: Any = None, outline: Optional[List[Dict[str, Any]]] = None) -> Decision:
    """
    Pick the visual and build its data.

    ``vms`` is an optional ``VisualDecision`` from the Visual Modality Selector;
    its STEM families (plots, traces, worked examples) are trusted when they came
    with a payload, because their extractors are specialised.
    """
    bullets = [b for b in (bullets or []) if b and b.strip()]
    raw_text = text or ""
    tbl = det_table(title, raw_text)
    if tbl:
        # the table is the slide; prose around it becomes notes via the residual-notes pass
        return Decision(tbl[0], tbl[1], tbl[2], tbl[3], tbl[4], [], takeaway=takeaway_for("COMPARE_TABLE", tbl[3]))
    sec = det_sections(title, raw_text)
    if sec:
        return Decision(sec[0], sec[1], sec[2], sec[3], sec[4], [], takeaway="")
    text = "\n".join(l for l in raw_text.split("\n") if not l.strip().startswith("|") and l.strip() != "[TABLE DATA]")
    ref = det_references(title, text)
    if ref:
        return Decision(ref[0], ref[1], ref[2], ref[3], ref[4], [], takeaway="")
    ser = det_series(title, raw_text)                    # before the table-debris filter: a log line is full of "|"
    if ser:
        return Decision(ser[0], ser[1], ser[2], ser[3], ser[4], [], takeaway=f"{ser[3]['y_label']} changes over {ser[3]['x_label'].lower()}s")
    raw_text = "\n".join(l for l in raw_text.split("\n") if not (l.count("|") >= 4 and len(re.findall(r"[A-Za-z]", l)) < 0.4 * len(l)))
    code = det_code(title, raw_text)
    if code:
        return Decision(code[0], code[1], code[2], code[3], code[4], [], takeaway="")
    qa = det_qa(title, raw_text)
    if qa:
        return Decision(qa[0], qa[1], qa[2], qa[3], qa[4], [], takeaway="")
    alg = det_algorithm(title, raw_text)
    if alg:
        return Decision(alg[0], alg[1], alg[2], alg[3], alg[4], [], takeaway="")
    sents = split_sentences(text) or [s for b in bullets for s in split_sentences(b)]
    sents = _dedupe_sents(sents)
    if not sents:
        sents = [title or "Key idea"]
    cands: List[Tuple[str, str, float, Dict[str, Any], str]] = []

    def add(d: Det) -> None:
        if d:
            cands.append(d)

    if vms is not None and getattr(vms, "family", "") in _STEM and getattr(vms, "data", None) and getattr(vms, "confidence", 0) >= 0.55:
        # Equations alone are not "worked examples" — those need real steps.
        eq_lines = sum(1 for s in sents if "=" in s)
        if not (vms.family == "WORKED_EXAMPLE" and eq_lines < 2):
            cands.append((vms.family, vms.variant, float(vms.confidence) + 0.4, vms.data, "specialised STEM extractor"))

    add(det_function(title, sents))
    add(det_worked(title, sents))
    add(det_labelled(title, sents, text))
    add(det_equation(title, sents))
    add(det_glossary(title, sents))
    add(det_outline(title, outline))
    add(det_agenda(title, sents, outline))
    add(det_outcomes(title, sents, bullets))
    add(det_compare(title, sents))
    add(det_parallel_table(title, sents))
    add(det_pros_cons(title, sents))
    add(det_matrix(title, sents))
    add(det_timeline(title, sents))
    add(det_chart(title, sents))
    add(det_funnel(title, sents))
    add(det_venn(title, sents))
    add(det_definition(title, sents))
    add(det_layers(title, sents))
    add(det_cycle(title, sents))
    add(det_flowchart(title, sents))
    add(det_process(title, sents))
    add(det_process_implicit(title, sents))
    add(det_cause_effect(title, sents))
    add(det_stats(title, sents))
    base = det_checklist_or_points(title, sents, bullets)
    if base and base[0] == "CHECKLIST":
        cands.append(base)

    # Mutual-exclusion tweaks learned from the gold set:
    fams = {c[0] for c in cands}
    if "CHART_PART_TO_WHOLE" in fams or "CHART_TREND" in fams:
        cands = [c for c in cands if c[0] not in {"STAT_TILES", "FUNNEL"}]
    if "SET_DIAGRAM" in fams:
        cands = [c for c in cands if c[0] not in {"COMPARE_TABLE", "STAT_TILES"}]
    if "FLOWCHART" in fams:                              # a branching procedure is drawn once, as a flowchart
        cands = [c for c in cands if c[0] not in {"PROCESS_LINEAR", "PROCESS_CYCLIC", "CHECKLIST", "KEY_POINTS"}]
    if "PROCESS_CYCLIC" in fams and "PROCESS_LINEAR" in fams:
        cands = [c for c in cands if c[0] != "PROCESS_LINEAR"]
    if {"FUNNEL", "STAT_TILES"} <= fams:
        cands = [c for c in cands if c[0] != "STAT_TILES"]
    if "TIMELINE" in fams:
        cands = [c for c in cands if c[0] not in {"STAT_TILES", "CAUSE_EFFECT", "PROCESS_LINEAR"}]
    if "LAYERS" in fams and "PROCESS_LINEAR" in fams:
        cands = [c for c in cands if c[0] != "PROCESS_LINEAR"]
    if {"DEFINITION", "FORMULA_CALLOUT"} & fams:
        cands = [c for c in cands if c[0] not in {"STAT_TILES", "CHART_CATEGORICAL", "CAUSE_EFFECT", "KEY_POINTS"}]

    if cands:
        cands.sort(key=lambda c: -c[2])
        fam, var, conf, data, why = cands[0]
        alts = [(c[0], c[2]) for c in cands[1:4]]
        return Decision(fam, var, min(conf, 0.97), _tidy_pairs(data), why, alts, takeaway=takeaway_for(fam, data))
    fam, var, conf, data, why = base or det_prose(title, sents) or ("KEY_POINTS", "grid", 0.5,
                                         {"cards": [{"heading": heading_for(s), "body": _strip_end(s)} for s in sents[:6]]},
                                         "no structure found — lossless key-point cards")
    return Decision(fam, var, conf, data, why, [], takeaway=takeaway_for(fam, data))
