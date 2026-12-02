"""A Jupyter / Colab notebook printed to PDF, read cell by cell.

Generic PDF readers flatten a notebook: code lines run together, printed number lists become walls of text, and a line
of output ("Enter Years of Experience: 2.5") is mistaken for a heading. Printed notebooks are regular, though: the text
is monospace, every code cell sits on a light-grey box and its output follows outside the box, and plots are images.

``is_notebook_pdf`` recognises that shape; ``notebook_to_markdown`` turns it into one section per step of the notebook:
the code (one statement per line), a short output (long number lists shortened, a printed DataFrame rebuilt as a table)
and the cell's plot as a figure anchored to that section.
"""
from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Tuple

from learnova.logging_config import logger
from learnova.parsers.pdf_images import extract_flat, is_blank, placed_images

_MONO = re.compile(r"(?i)mono|courier|consol|menlo|code|inconsolata|source ?code")


def _is_cell_box(d: Dict[str, Any], width: float) -> bool:
    fill = d.get("fill")
    r = d.get("rect")
    return bool(fill and r is not None and len(fill) == 3 and all(0.88 <= c < 0.995 for c in fill)
                and r.width >= 0.55 * width and r.height >= 10)


def is_notebook_pdf(path: str, sample: int = 4) -> bool:
    """Mostly monospace text with full-width light-grey code boxes: a printed notebook."""
    try:
        import fitz

        doc = fitz.open(path)
    except Exception:
        return False
    mono = total = boxes = 0
    for page in list(doc)[:sample]:
        for b in page.get_text("dict")["blocks"]:
            for l in b.get("lines", []):
                for s in l["spans"]:
                    n = len(s["text"].strip())
                    total += n
                    mono += n if _MONO.search(s["font"]) else 0
        boxes += sum(1 for d in page.get_drawings() if _is_cell_box(d, page.rect.width))
    return total > 200 and mono >= 0.6 * total and boxes >= 2


def _cell_boxes(page) -> List[Tuple[float, float]]:
    spans = sorted((d["rect"].y0, d["rect"].y1) for d in page.get_drawings() if _is_cell_box(d, page.rect.width))
    merged: List[List[float]] = []
    for y0, y1 in spans:
        if merged and y0 < merged[-1][1] - 2:          # the same box drawn twice; boxes that only touch stay apart
            merged[-1][1] = max(merged[-1][1], y1)
        else:
            merged.append([y0, y1])
    return [(a, b) for a, b in merged]


_CODE_START = re.compile(r"^\s*(?:import|from|def|class|for|while|if|elif|else|try|except|with|return|print|plt\.|np\.|pd\.|df\b|sns\.|#)")
_ASSIGN = re.compile(r"^\s*[A-Za-z_][\w.]*(?:\[[^\]]*\])*(?:\s*,\s*[A-Za-z_]\w*)*\s*(?:[+\-*/]?=)\s*(.+)$")


def _is_code_line(line: str) -> bool:
    s = line.strip()
    if not s:
        return False
    if _CODE_START.match(s) or re.match(r"^[A-Za-z_][\w.]*\(.*\)\s*$", s) or re.fullmatch(r"[A-Za-z_]\w*", s):
        return True                                       # a statement, a call, or a bare name shown by the notebook
    m = _ASSIGN.match(s)
    if not m:
        return False
    rhs = m.group(1)
    if re.search(r"[A-Za-z_(\[]", rhs):                   # "X = np.array(...)", "beta1 = numerator / denominator"
        return True
    return " = " not in s                                 # "errors=0" is code; "Slope = 2.333…" is printed output


def _items(doc) -> List[Dict[str, Any]]:
    """Blocks in reading order across pages: each grey box is one block of code or of output; plots are images."""
    out: List[Dict[str, Any]] = []
    for page in doc:
        boxes = _cell_boxes(page)
        rows: List[Tuple[float, Dict[str, Any]]] = []
        groups: Dict[int, List[Tuple[float, str]]] = {}
        for b in page.get_text("dict")["blocks"]:
            if b.get("type") != 0:
                continue
            for l in b.get("lines", []):
                text = "".join(s["text"] for s in l["spans"]).rstrip()
                if not text.strip():
                    continue
                y = (l["bbox"][1] + l["bbox"][3]) / 2
                k = next((i for i, (a, z) in enumerate(boxes) if a - 1 <= y <= z + 1), -1 - len(groups))
                groups.setdefault(k, []).append((l["bbox"][1], text))
        for k, lines in groups.items():
            lines.sort()
            texts = [t for _, t in lines]
            code = sum(_is_code_line(t) for t in texts) >= 0.5 * len(texts)
            rows.append((lines[0][0], {"kind": "code" if code else "out", "lines": texts}))
        for info in placed_images(page):
            x0, y0, x1, y1 = info["bbox"]
            if (x1 - x0) * (y1 - y0) < 0.04 * page.rect.width * page.rect.height or not info.get("xref"):
                continue
            try:
                img = extract_flat(doc, info["xref"])
            except Exception:
                img = None
            if img and img.get("image") and not is_blank(img["image"]):
                rows.append((y0, {"kind": "img", "bytes": img["image"], "ext": img.get("ext", "png")}))
        rows.sort(key=lambda r: r[0])
        out.extend(r[1] for r in rows)
    return out


def _cells(items: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Group into cells: a block of code, then the output blocks and plots that follow it."""
    cells: List[Dict[str, Any]] = []
    for it in items:
        if it["kind"] == "code":
            if cells and not cells[-1]["out"] and not cells[-1]["imgs"] and cells[-1]["code"]:
                cells[-1]["code"].extend(it["lines"])     # a cell split by a page break
            else:
                cells.append({"code": list(it["lines"]), "out": [], "imgs": []})
        else:
            if not cells:
                cells.append({"code": [], "out": [], "imgs": []})
            if it["kind"] == "img":
                cells[-1]["imgs"].append(it)
            else:
                cells[-1]["out"].extend(it["lines"])
    return cells


def _code_lines(cell: Dict[str, Any]) -> List[str]:
    """Code lines as printed (the PDF keeps their leading spaces, so indentation survives); a statement the printer
    wrapped onto a second line ("... (df['Salary'] -" / "y_bar))") is joined back."""
    out: List[str] = []
    for line in cell["code"]:
        if out and (out[-1].count("(") > out[-1].count(")") or out[-1].rstrip().endswith(("-", "+", "*", "/", ",", "\\"))
                    or line.lstrip().startswith(("/", ")", "*"))):
            out[-1] = out[-1].rstrip() + " " + line.strip()
        else:
            out.append(line.rstrip())
    return out


_SECTION_RULES = [
    (r"\bread_csv\(|\.head\(\)", "Loading the dataset"),
    (r"\bpolyfit\(", "Fitting a straight line with NumPy"),
    (r"\[['\"]Predicted_?\w*['\"]\]\s*=", "Adding the predictions to the table"),
    (r"\bbeta1\b|\bnumerator\b", "Computing the slope and intercept"),
    (r"\binput\(", "Predicting from a user's input"),
    (r"(?i)\bmse\b|\brmse\b|squarederror", "Measuring the error (MSE and RMSE)"),
    (r"(?i)\bepoch|learning_rate|gradient", "Training with gradient descent"),
    (r"(?i)\bcost_history\b", "Tracking the cost while training"),
    (r"(?i)train_test_split", "Splitting into training and test data"),
    (r"(?i)LinearRegression\(|\.fit\(", "Fitting the model with scikit-learn"),
    (r"(?i)\.predict\(", "Predicting with the model"),
    (r"\bplt\.(?:scatter|plot)\(", "Plotting the data"),
    (r"^\s*(?:import|from)\s", "Setting up the libraries"),
]


def _section_name(code: List[str]) -> str:
    for l in code:                                         # the author's own comment names the step: "#Predicting The Value"
        m = re.match(r"^\s*#+\s*([A-Za-z].{3,60})$", l)
        if m:
            t = m.group(1).strip()
            return t[:1].upper() + t[1:].lower() if t.istitle() or t.isupper() else t[:1].upper() + t[1:]
    joined = "\n".join(code)
    m = re.search(r"plt\.title\(\s*['\"]([^'\"]{4,60})['\"]", joined)
    for pat, name in _SECTION_RULES:
        if re.search(pat, joined, re.M):
            return m.group(1) if (m and name == "Plotting the data") else name
    return m.group(1) if m else ""


def _frame_table(out: List[str]) -> Optional[List[List[str]]]:
    """A printed DataFrame ("YearsExperience Salary" / "0 1.1 39343.0" …) as rows of cells."""
    if len(out) < 3:
        return None
    head = out[0].split()
    if not (1 <= len(head) <= 6 and all(re.match(r"^[A-Za-z_]\w*$", h) for h in head)):
        return None
    rows = []
    for l in out[1:]:
        cells = l.split()
        if len(cells) == len(head) + 1 and re.fullmatch(r"\d+", cells[0]):
            rows.append(cells[1:])
        elif rows:
            break
    return [head] + rows if len(rows) >= 2 else None


def _short_output(out: List[str], keep: int = 5) -> List[str]:
    """Printed output, shortened: a long list of numbers keeps its first values and a count."""
    text = [l.strip() for l in out if l.strip()]
    flat = " ".join(text)
    nums = re.findall(r"-?\d+\.\d+|-?\d+", flat)
    if len(nums) >= 6 and len(re.findall(r"[A-Za-z]{3,}", flat)) <= 3:
        shown = ", ".join(f"{float(n):.4g}" if "." in n else n for n in nums[:5])
        return [f"{shown}, … ({len(nums)} values)"]
    if len(text) > keep:
        return text[:keep - 1] + [f"… {len(text) - keep + 1} more lines"]
    return text


def _plot_caption(code: str) -> Dict[str, str]:
    """What a plotting cell draws, from its own calls: plt.title, the axis labels and the legend labels."""
    def arg(fn: str) -> str:
        m = re.search(r"plt\.%s\(\s*f?['\"]([^'\"]{1,60})['\"]" % fn, code)
        return m.group(1).strip() if m else ""

    title, x, y = arg("title"), arg("xlabel"), arg("ylabel")
    labels = re.findall(r"label\s*=\s*['\"]([^'\"]{2,40})['\"]", code)
    parts = []
    if x and y:
        parts.append(f"The chart plots {y} against {x}.")
    if labels:
        parts.append("It shows " + ", ".join(labels[:-1]) + (" and " if len(labels) > 1 else "") + labels[-1] + ".")
    if re.search(r"\bscatter\(", code) and not labels:
        parts.append("Each dot is one row of the data.")
    if re.search(r"cost|loss", code, re.I) and not parts:
        parts.append("The curve shows the cost falling as training goes on.")
    return {"title": title, "text": " ".join(parts)}


def notebook_to_markdown(path: str) -> Optional[Dict[str, Any]]:
    """Markdown with one section per notebook step, plus the plots as assets anchored to their section."""
    try:
        import fitz

        doc = fitz.open(path)
    except Exception as exc:
        logger.warning("notebook reader could not open %s (%s)", path, exc)
        return None
    cells = [c for c in _cells(_items(doc)) if c["code"] or c["out"] or c["imgs"]]
    if not cells:
        return None
    md: List[str] = []
    assets: List[Dict[str, Any]] = []
    prev, unit = "", 0
    seen: Dict[str, int] = {}
    data = ""
    for c in cells:
        code = _code_lines(c)
        joined = "\n".join(code)
        csv = re.search(r"read_csv\(\s*['\"](?:.*/)?([\w-]+)\.csv", joined)
        if csv:
            data = "the " + csv.group(1).replace("_", " ").replace("-", " ")
        name = _section_name(code) or prev or "Notebook"
        if name != prev and name in seen:                # the same step again: say what is different this time
            tag = ("gradient descent model" if re.search(r"(?i)_GD\b|gradient|epoch", joined)
                   else "scikit-learn model" if re.search(r"\bmodel\.|LinearRegression|sklearn", joined)
                   else "test data" if re.search(r"(?i)\btest\b", joined) else data)
            if tag and f"{name}: {tag}" not in seen:
                name = f"{name}: {tag[:1].upper() + tag[1:]}"
        seen[name] = seen.get(name, 0) + 1
        if name != prev:
            unit += 1
            md.append(f"## {name}")
            prev = name
        body = [l for l in code if not re.match(r"^\s*#", l)]
        if body:
            md.append("")
            md.extend(body)
        out = list(c["out"])
        table = _frame_table(out)
        if table:
            md.append("")
            md.append("[TABLE DATA]")
            md.append("| " + " | ".join(table[0]) + " |")
            md.append("|" + "---|" * len(table[0]))
            md.extend("| " + " | ".join(r) + " |" for r in table[1:7])
            if len(table) > 7:
                md.append(f"({len(table) - 1} rows in all)")
        elif out:
            md.append("")
            md.extend(f"Output: {o}" for o in _short_output(out))
        md.append("")
        if c["imgs"]:                                   # the plot gets its own slide, right after its code
            cap = _plot_caption("\n".join(code))
            head = cap["title"] or f"{name}: the plot"
            if head == name:
                head = f"{name}: the plot"
            unit += 1
            md.append(f"## {head}")
            md.append("")
            md.append(cap["text"] or "The figure this code draws.")
            md.append("")
            prev = head
            for im in c["imgs"]:
                assets.append({"index": len(assets), "bytes": im["bytes"], "ext": im["ext"], "unit_index": unit,
                               "unit_title": head, "unit_text": cap["text"]})
    logger.info("notebook reader: %d cells, %d sections, %d plots", len(cells), unit, len(assets))
    return {"markdown": "\n".join(md).strip() + "\n", "assets": assets, "pages": len(doc)}
