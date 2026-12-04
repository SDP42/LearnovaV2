"""
Labs made on the spot for topics no built-in lab covers.

Two ways, tried in order:

1. **AI-written** (only with a provider key): the model writes the lab's own logic — presets, inputs and a
   ``build(input) -> frames`` function — for exactly this topic. The JavaScript is syntax-checked with Node before use;
   anything that fails falls through to (2).
2. **Built from the slide** (always available, offline): the slide's structure becomes a step-through —
   a process is walked step by step with each step's explanation, a comparison is explored row by row, a timeline
   event by event, and concepts are revealed one at a time with a check-yourself prompt. The student can edit the
   points and replay.

Generated pages are cached in ``.data/labs/auto`` and served like any other lab (``/api/labs/{id}``).
"""

from __future__ import annotations

import hashlib
import json
import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from learnova.config import DATA_DIR
from learnova.labs.engine import page
from learnova.logging_config import logger

AUTO_DIR = DATA_DIR / "labs" / "auto"

_KIND = {
    "PROCESS_LINEAR": "process", "PROCESS_CYCLIC": "process", "CAUSE_EFFECT": "process", "WORKED_EXAMPLE": "process",
    "TIMELINE": "timeline", "COMPARE_TABLE": "compare", "COMPARE_VISUAL": "compare",
    "LIST_STRUCTURED": "concepts", "KEY_POINTS": "concepts", "OUTLINE": "concepts", "DEFINITION": "concepts", "LAYERS": "process",
    "FUNNEL": "process",
}

# Client-side builder for structure labs: input = {title, kind, items:[{head, body}], cols?}
_GENERIC_JS = r"""
const SLIDE = __SLIDE__;
const PRESETS=[{tag:'From this slide',name:SLIDE.title,desc:SLIDE.blurb,input:SLIDE}];
function fill(i){$('#items').value=i.items.map(x=>x.body?`${x.head}: ${x.body}`:x.head).join('\n');$('#kind').value=i.kind}
function readInputs(){return {...SLIDE,kind:$('#kind').value,items:$('#items').value.split('\n').map(l=>l.trim()).filter(Boolean).map(l=>{const k=l.indexOf(':');return k>0&&k<60?{head:l.slice(0,k).trim(),body:l.slice(k+1).trim()}:{head:l,body:''}})}}
function build(inp){
 const it=inp.items;if(it.length<2)throw new Error('Give at least two points, one per line (heading: explanation).');
 const F=[];const n=it.length;
 if(inp.kind==='compare'&&inp.cols){
  const C=inp.cols;const rows=it.map(x=>x.cells||[x.head,x.body]);
  const view=r=>'<table class="t"><tr>'+C.map(c=>`<th>${esc(c)}</th>`).join('')+'</tr>'+rows.map((row,k)=>'<tr>'+row.map((c,j)=>`<td class="${k===r?(j===0?'cur':'src'):k<r?'ok':''}" style="text-align:left">${k<=r||j===0?esc(c):'·'}</td>`).join('')+'</tr>').join('')+'</table>';
  F.push({k:'Set up',title:inp.title,view:view(-1),explain:`<p>Compare <b>${esc(C.slice(1).join(' and '))}</b> one criterion at a time. Before each step, guess the answer, then check.</p>`});
  rows.forEach((row,k)=>F.push({k:`Row ${k+1} of ${rows.length}`,title:row[0],view:view(k),explain:'<p>'+C.slice(1).map((c,j)=>`<b>${esc(c)}:</b> ${esc(row[j+1]||'—')}`).join('<br>')+'</p><p class="small">What is the key difference here, in your own words?</p>'}));
  F.push({k:'Recap',title:'All criteria side by side',view:view(rows.length),explain:'<p>Look down each column: which option wins on most criteria, and when would you pick the other one?</p>'});
  return F}
 if(inp.kind==='process'||inp.kind==='timeline'){
  const tl=inp.kind==='timeline';
  const view=cur=>'<div style="display:flex;flex-wrap:wrap;gap:10px;align-items:stretch">'+it.map((x,k)=>`<div style="flex:1 1 150px;min-width:140px;border-radius:12px;padding:10px 12px;border:1.5px solid ${k===cur?'var(--hl-line)':'var(--line)'};background:${k===cur?'var(--hl)':k<cur?'var(--ok-soft)':'var(--grid)'};opacity:${k>cur&&cur>=0?.55:1}"><div class="small" style="font-weight:700">${tl?'':'STEP '}${tl?esc(x.head):k+1}</div><div style="font-weight:700;margin:2px 0">${tl?'':esc(x.head)}</div><div class="small">${k<=cur&&x.body?esc(x.body):''}</div></div>${k<n-1?'<div style="align-self:center;font-weight:800;color:var(--accent)">→</div>':''}`).join('')+'</div>';
  F.push({k:'Set up',title:inp.title,view:view(-1),explain:`<p>This ${tl?'timeline has':'process has'} <b>${n}</b> ${tl?'events':'steps'}. Step through them; before each one, try to say what comes next and why.</p>`});
  it.forEach((x,k)=>F.push({k:`${tl?'Event':'Step'} ${k+1} of ${n}`,title:x.head,view:view(k),explain:`${x.body?`<p>${esc(x.body)}</p>`:''}${k>0?`<p class="small">It follows “${esc(it[k-1].head)}”${k<n-1?` and leads to “${esc(it[k+1].head)}”.`:' and completes the sequence.'}</p>`:''}`}));
  F.push({k:'Recap',title:'The whole sequence',view:view(n),explain:'<div class="formula">'+it.map((x,k)=>(tl?'':(k+1)+'. ')+x.head).join('\n')+'</div><p>Cover the screen and try to list the steps in order.</p>'});
  return F}
 const view=(cur,reveal)=>'<div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(200px,1fr));gap:10px">'+it.map((x,k)=>`<div style="border-radius:12px;padding:12px;border:1.5px solid ${k===cur?'var(--hl-line)':'var(--line)'};background:${k===cur?'var(--hl)':k<cur||(k===cur&&reveal)?'var(--ok-soft)':'var(--grid)'}"><div style="font-weight:700">${esc(x.head)}</div><div class="small">${(k<cur||(k===cur&&reveal))&&x.body?esc(x.body):(x.body?'<i>tap Step to reveal</i>':'')}</div></div>`).join('')+'</div>';
 F.push({k:'Set up',title:inp.title,view:view(-1,false),explain:`<p><b>${n}</b> ideas on this slide. For each one, first try to explain it yourself, then reveal the slide's explanation.</p>`});
 it.forEach((x,k)=>{if(x.body)F.push({k:`Idea ${k+1} · think`,title:x.head,view:view(k,false),explain:`<p>What does <b>${esc(x.head)}</b> mean? Say it in one sentence before you continue.</p>`});
  F.push({k:`Idea ${k+1} · check`,title:x.head,view:view(k,true),explain:x.body?`<p>${esc(x.body)}</p>`:'<p>Connect this point to the one before it.</p>'})});
 F.push({k:'Recap',title:'All ideas',view:view(n,true),explain:'<p>Which two ideas are most closely connected? Explain the link.</p>'});
 return F}
"""

_GENERIC_INPUTS = ('<div class="row"><div><label for="items">Points (one per line, “heading: explanation”)</label><textarea id="items"></textarea></div>'
                   '<div><label for="kind">Walk through as</label><select id="kind" style="font:500 .9rem var(--mono);padding:8px;border-radius:8px">'
                   '<option value="process">Steps in order</option><option value="timeline">Timeline</option><option value="concepts">Ideas to check</option>'
                   '<option value="compare">Comparison</option></select></div></div>')


def _items_from(family: str, data: Dict[str, Any], bullets: List[str]) -> Tuple[str, List[Dict[str, Any]], Optional[List[str]]]:
    kind = _KIND.get(family, "concepts")
    d = data or {}
    items: List[Dict[str, Any]] = []
    cols = None
    if kind == "compare" and d.get("headers") and d.get("rows"):
        cols = [str(h) or "Criterion" for h in d["headers"]][:4]
        for r in d["rows"][:8]:
            cells = [str(c) for c in r][:len(cols)]
            items.append({"head": cells[0], "body": " · ".join(cells[1:]), "cells": cells})
    elif kind == "compare" and d.get("pros") and d.get("cons"):
        kind = "concepts"
        items = [{"head": "Advantage", "body": str(p)} for p in d["pros"][:4]] + [{"head": "Drawback", "body": str(c)} for c in d["cons"][:4]]
    elif kind in {"process", "timeline"}:
        for st in (d.get("stages") or d.get("steps") or d.get("nodes") or d.get("events") or d.get("levels") or d.get("rows") or [])[:8]:
            if isinstance(st, dict):
                head = st.get("label") or st.get("title") or st.get("step") or st.get("date") or ""
                body = st.get("detail") or st.get("reason") or st.get("description") or (st.get("title") if st.get("date") else "") or ""
                items.append({"head": str(head)[:80], "body": str(body)[:240]})
            else:
                items.append({"head": str(st)[:80], "body": ""})
    else:
        for c in (d.get("cards") or d.get("items") or d.get("groups") or [])[:8]:
            if isinstance(c, dict):
                head = c.get("heading") or c.get("term") or c.get("title") or c.get("label") or ""
                body = c.get("body") or c.get("definition") or c.get("detail") or " · ".join(map(str, c.get("items") or []))
                items.append({"head": str(head)[:80], "body": str(body)[:240]})
        if not items and d.get("term"):
            items = [{"head": str(d["term"]), "body": str(d.get("definition", ""))}] + [{"head": "Note", "body": str(x)} for x in (d.get("notes") or [])[:3]]
    if len(items) < 2:                                   # fall back to the slide's own points
        items = []
        for b in bullets[:8]:
            b = str(b).strip()
            m = re.match(r"^(.{3,60}?)\s*[:—–-]\s+(.{8,})$", b)
            items.append({"head": m.group(1), "body": m.group(2)[:240]} if m else {"head": b[:80], "body": ""})
        kind = kind if kind != "compare" else "concepts"
    items = [x for x in items if x["head"].strip()]
    return kind, items, cols


def _node_ok(js: str) -> bool:
    node = shutil.which("node")
    if not node:
        return False
    with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False) as fh:
        fh.write(js)
        path = fh.name
    try:
        return subprocess.run([node, "--check", path], capture_output=True, timeout=10).returncode == 0
    except Exception:
        return False
    finally:
        Path(path).unlink(missing_ok=True)


_RUN_HARNESS = r"""
const _els={};
function _el(sel){if(!_els[sel]){let _v='';const e={innerHTML:'',textContent:'',checked:false,disabled:false,style:{},dataset:{},options:[],selectedIndex:0,
 classList:{add(){},remove(){},toggle(){},contains(){return false}},addEventListener(){},removeEventListener(){},setAttribute(){},getAttribute(){return null},
 appendChild(){},querySelector:_el,querySelectorAll(){return []},focus(){}};Object.defineProperty(e,'value',{get(){return _v},set(x){_v=String(x)}});Object.defineProperty(e,'valueAsNumber',{get(){return parseFloat(_v)}});_els[sel]=e}return _els[sel]}
const document={querySelector:_el,getElementById:id=>_el('#'+id),querySelectorAll:()=>[],createElement:t=>_el('<'+t+Math.random()),addEventListener(){},body:_el('body')};
const window={addEventListener(){}};
const $=s=>document.querySelector(s);
const esc=s=>String(s).replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
const fmt=v=>{const n=Number(v);if(!isFinite(n))return String(v);if(n===0)return '0';if(Math.abs(n)>=0.001)return (+n.toPrecision(4)).toString();return n.toExponential(2)};
function gcd(a,b){return b?gcd(b,a%b):a}
const frac=(a,b)=>{if(b===0)return '—';const g=gcd(a,b)||1;return b/g===1?String(a/g):`${a/g}/${b/g}`};
__JS__
;(function(){
 if(!Array.isArray(PRESETS)||!PRESETS.length)throw new Error('PRESETS must be a non-empty array');
 for(const p of PRESETS){fill(p.input);const F=build(readInputs());
  if(!Array.isArray(F)||F.length<2)throw new Error('build() must return an array of at least 2 frames');
  if(F[F.length-1].k!=='Answer')throw new Error("the last frame must have k:'Answer'");
  for(const f of F)if(typeof f.view!=='string'||typeof f.explain!=='string')throw new Error('every frame needs view and explain as strings');
  if(F.some(f=>f.view.includes('<svg'))){const shapes=new Set(F.map(f=>f.view.replace(/>[^<]*</g,'><')));
   if(shapes.size<Math.min(3,F.length-1))throw new Error('in preset "'+(p.name||'')+'" the drawing does not change between frames: every preset must make objects visibly move (non-zero speeds, computed from the inputs)')}}
})();
"""


def _node_run(js: str) -> Optional[str]:
    """Run the lab once per preset (fill → readInputs → build) against a stub page; None when it works, else the error.
    A syntax check alone let through code that crashed on load (jQuery's ``$(…).val()`` on a plain element)."""
    node = shutil.which("node")
    if not node:
        return None if _node_ok(js) else "syntax error"
    with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False) as fh:
        fh.write(_RUN_HARNESS.replace("__JS__", js))
        path = fh.name
    try:
        r = subprocess.run([node, path], capture_output=True, timeout=10, text=True)
        if r.returncode == 0:
            return None
        lines = [ln.strip() for ln in (r.stderr or "").splitlines() if re.match(r"^\s*\w*Error\b", ln)]
        return (lines[0] if lines else (r.stderr or "failed").strip().splitlines()[-1])[:300]
    except Exception as exc:
        return f"could not run: {exc}"
    finally:
        Path(path).unlink(missing_ok=True)


_LLM_SYSTEM = (
    "You write the logic for ONE interactive teaching lab, in plain browser JavaScript (no libraries, no network). A shared engine "
    "already provides: $(selector), esc(text), fmt(number), frac(a,b), and runs your code. $ is document.querySelector: it returns a plain "
    "DOM element, so use .value / .innerHTML / .textContent, never jQuery methods such as .val(), .html() or .text(). You must define:\n"
    "  const PRESETS=[{tag,name,desc,input}, ...]  // 2 or 3 worked examples with concrete numbers or words\n"
    "  function fill(input)      // put input into the form fields you declare\n"
    "  function readInputs()     // read the form fields back into an input object\n"
    "  function build(input)     // return frames: [{k:'short label', title:'what this step decides', explain:'HTML: why, with the arithmetic', view:'HTML: the current state, e.g. a <table class=\"t\"> with <td class=\"cur\"> for the cell being decided, class=\"ok\"/\"src\"/\"path\" for others'}]\n"
    "Each frame is ONE small decision a beginner can follow. Compute every number in code; never hard-code results. "
    "When the topic involves objects, motion, forces or any quantity that can be drawn, make it a SIMULATION of 6 to 10 frames that "
    "together play the situation over time (e.g. the state at t = 0, 1, 2, 3 s; before, during and after a collision). Each frame's view "
    "is an inline <svg viewBox=\"0 0 640 260\" width=\"100%\"> drawn from computed values: a ground line with distance tick marks; each object "
    "a large rounded rect (at least 70x44) or circle at its computed position, filled solid var(--accent) or var(--ink) (never a pale colour), its name and mass written inside in white; a force arrow "
    "(stroke var(--accent), width 4, with an arrowhead) and a velocity arrow (stroke var(--ink)) whose lengths are proportional to the values, "
    "each labelled ABOVE its arrow; faded copies of the object at its earlier positions as a motion trail; and a readout in the top-right "
    "corner (t, v, s or the quantities that matter). Every text at least 14px, nothing overlapping. When the slide compares cases (a light "
    "and a heavy object, before and after), draw them in two lanes one above the other. Changing the inputs must redraw everything. "
    "Inside <svg> use only SVG elements: <tspan font-weight=\"bold\"> instead of <b>, never <b>, <br>, <sup> or <div> in a drawing. "
    "Keep every label and the readout inside the viewBox. No LaTeX anywhere (no $, \\text, \\frac, \\mathbf): write maths as plain "
    "HTML such as v = a × t, s = ½·a·t<sup>2</sup>. Convert every input with parseFloat in readInputs. "
    "Every preset must make something visibly move or change from frame to frame (non-zero speeds; e.g. a recoil preset gives the "
    "bullet a firing speed and computes the gun's recoil). Draw an arrow only when its value is not zero, and put its label at least "
    "18px above the arrow so text never touches an arrowhead. "
    "Use CSS colours only: var(--accent), var(--ink), var(--line), var(--ok-soft), var(--hl). "
    "The first frame sets up the problem; the LAST frame must have k:'Answer' and state the final result in plain words. "
    "Reply with exactly three fenced blocks and nothing else:\n"
    "```json\n{\"title\":\"... Lab\",\"lead\":\"one-sentence HTML intro\",\"cond\":\"the key formula or rule\",\"ideas\":[\"3-4 key ideas\"]}\n```\n"
    "```html\n<the form fields with the ids your fill/readInputs use: <div class=row><div><label for=..>..</label><input id=.. type=text></div>...</div>>\n```\n"
    "```javascript\n<the JavaScript>\n```"
)


def _llm_lab(topic: str, text: str) -> Optional[Dict[str, Any]]:
    try:
        from learnova.ai import assist
        if not assist.llm_available():
            return None
        from learnova.providers.router import TASK_LAB, get_router

        prompt = f"Topic: {topic}\nWhat the slide says:\n{text[:1500]}"
        for attempt in range(2):                                         # one repair round with the error the run gave
            raw = get_router().generate(prompt, system_prompt=_LLM_SYSTEM,
                                        task=TASK_LAB, temperature=0.2, max_tokens=5500, timeout=90.0)
            obj = _parse_lab_reply(raw)
            err = _lab_problem(obj)
            if not err:
                return obj
            logger.info("labs.auto: AI lab for %r rejected (%s)%s", topic, err, ", asking for a fix" if attempt == 0 else "")
            prompt = (f"Topic: {topic}\nWhat the slide says:\n{text[:1500]}\n\nYour previous answer failed when run: {err}\n"
                      f"Previous js:\n{str((obj or {}).get('js', ''))[:3000]}\nReply with the corrected full JSON.")
    except Exception as exc:
        logger.info("labs.auto: AI lab failed: %s", exc)
    return None


def _parse_lab_reply(raw: str) -> Optional[Dict[str, Any]]:
    """The reply's ```json (title, lead, cond, ideas), ```html (inputs) and ```javascript blocks; code kept out of JSON so no
    model has to escape a whole program into a string. A single JSON object with js/inputs keys (the older form) still works."""
    raw = raw or ""
    blocks = {m.group(1).lower(): m.group(2) for m in re.finditer(r"```\s*(json|html|javascript|js)\s*\n([\s\S]*?)```", raw, re.I)}
    from learnova.ai import assist

    obj = assist._json_block(blocks.get("json") or raw)                  # noqa: SLF001
    obj = obj if isinstance(obj, dict) else {}
    js = blocks.get("javascript") or blocks.get("js")
    if js:
        obj["js"] = js.strip()
    if blocks.get("html"):
        obj["inputs"] = blocks["html"].strip()
    return obj or None


def _lab_problem(obj: Any) -> Optional[str]:
    """Why a model's lab can't be used, or None."""
    if not isinstance(obj, dict) or not all(isinstance(obj.get(k), str) for k in ("js", "inputs", "title")):
        return "reply was not the JSON object with js, inputs and title"
    js = obj["js"]
    if "</script" in js.lower() or re.search(r"\b(?:fetch|XMLHttpRequest|eval|document\.cookie|localStorage)\b|\bimport\s*\(", js):
        return "the lab must not use the network, eval or storage"     # a lab never talks to the network or storage
    if not all(re.search(rf"\b{name}\b", js) for name in ("PRESETS", "function build", "function fill", "function readInputs")):
        return "js must define PRESETS, fill, readInputs and build"
    if re.search(r"\\{1,2}(?:frac|text|mathbf|mathrm|times|cdot|sqrt)\b|\$[^${<\n]{1,60}\$", js):
        return "LaTeX found ($…$, \\frac, \\text): write maths as plain HTML such as v = a × t or s = ½·a·t<sup>2</sup>"
    return _node_run(js)


def lab_for_slide(title: str, text: str, family: str, data: Dict[str, Any], bullets: List[str], use_ai: bool = True) -> Optional[Dict[str, Any]]:
    """{id, name, html} for a slide, generated now (or read from the cache)."""
    clean_title = re.sub(r"\s*\(\d+/\d+\)\s*$", "", str(title)).strip() or "This topic"
    kind, items, cols = _items_from(family, data, bullets)
    sim_only = family not in AUTO_FAMILIES                    # a formula / law slide: an AI simulation or nothing
    try:
        from learnova.ai import assist

        from learnova.ai.escalation import offline_lab_ok, should_escalate

        ai_on = bool(use_ai and assist.llm_available() and should_escalate("lab", sim_only or not offline_lab_ok(items, kind)))
    except Exception:
        ai_on = False
    key = hashlib.sha1(json.dumps([clean_title, kind, items, cols, ai_on], sort_keys=True).encode()).hexdigest()[:12]
    lab_id = f"auto-{key}"
    path = AUTO_DIR / f"{lab_id}.html"
    if path.is_file():
        html_text = path.read_text(encoding="utf-8")
        name = re.search(r"<title>(.*?)</title>", html_text)
        return {"id": lab_id, "name": name.group(1) if name else f"{clean_title} lab", "html": html_text}
    obj = _llm_lab(clean_title, text) if ai_on else None
    if obj:
        html_text = page(title=obj["title"][:80], h1=obj["title"][:80], topics=clean_title.lower(), lead=obj.get("lead", ""), cond=obj.get("cond", ""),
                         view="Interactive view", inputs=obj["inputs"], ideas=[str(x) for x in (obj.get("ideas") or [])][:5], js=obj["js"])
        name = obj["title"][:80]
    else:
        if sim_only or len(items) < 3 or (kind == "concepts" and sum(1 for x in items if x.get("body")) < 3):
            return None                                       # too little structure to be worth a lab
        blurb = {"process": "Walk the steps in order, one at a time.", "timeline": "Move through the events in order.",
                 "compare": "Explore the comparison one criterion at a time.", "concepts": "Think first, then reveal each idea."}[kind]
        slide = {"title": clean_title, "kind": kind, "items": items, "cols": cols, "blurb": blurb}
        js = _GENERIC_JS.replace("__SLIDE__", json.dumps(slide, ensure_ascii=False).replace("</", "<\\/"))
        name = f"{clean_title} — step-through"
        html_text = page(title=name, h1=f"{clean_title}, step by step", topics=clean_title.lower(),
                         lead=f"An interactive walk-through of <b>{clean_title}</b>, built from the lecture's own content. {blurb}",
                         cond=f"{len(items)} {'steps' if kind == 'process' else 'events' if kind == 'timeline' else 'rows' if kind == 'compare' else 'ideas'}",
                         view="Walk-through", inputs=_GENERIC_INPUTS,
                         ideas=["Predict before you reveal: retrieval beats re-reading.", "Explain each point in one sentence of your own.",
                                "Edit the points below to make your own walk-through."], js=js)
    try:
        AUTO_DIR.mkdir(parents=True, exist_ok=True)
        path.write_text(html_text, encoding="utf-8")
    except OSError:
        pass
    return {"id": lab_id, "name": name, "html": html_text}


AUTO_FAMILIES = set(_KIND)

# Slides with no list structure that still teach a quantity or a law (F = ma, p = mv, a recoil): only an AI-written lab
# can make them interactive, so these get one when a key is set and the slide is about something you can compute and draw.
SIM_FAMILIES = {"FORMULA_CALLOUT", "STEPPER", "QUOTE", "PROSE", "DEFINITION", "KEY_POINTS"}
_SIM_SIGNAL = re.compile(
    r"\b[A-Za-z][A-Za-z0-9_]{0,3}\s*=\s*[A-Za-z0-9(]|\blaws? of\b|\b(?:force|mass|velocity|speed|acceleration|momentum|"
    r"inertia|friction|gravity|energy|work|power|pressure|density|current|voltage|resistance|frequency|wavelength|"
    r"collision|recoil|projectile|orbit|torque|probability|interest|growth rate|half-life|concentration)\b", re.I)


def simulatable(title: str, text: str) -> bool:
    """A slide about a quantity, a formula or a physical law: something a student can change and watch."""
    return len(_SIM_SIGNAL.findall(f"{title} {text}")) >= 2
