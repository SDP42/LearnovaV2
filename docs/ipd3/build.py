"""IPD-III report in the department's prescribed format (cover, declaration, certificate, contents, lists, 11 sections).

    /opt/anaconda3/bin/python docs/ipd3/build.py        # needs pandoc and LibreOffice (soffice)

Two passes: the first build is rendered to PDF to find where each heading, table and figure lands, the second writes those
page numbers into the Table of Contents and the lists.
"""
import copy
import pathlib
import re
import shutil
import subprocess

import fitz
from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_BREAK, WD_TAB_ALIGNMENT, WD_TAB_LEADER
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor

HERE = pathlib.Path(__file__).resolve().parent
PANDOC = shutil.which("pandoc") or "/opt/anaconda3/bin/pandoc"
SOFFICE = shutil.which("soffice") or "/Applications/LibreOffice.app/Contents/MacOS/soffice"
FONT = "Times New Roman"
OUT = "Learnova_IPD_III_Report"

TITLE = "Learnova: Redesigning Outdated PPTs into Modern Teaching Tools – An AI-Powered Makeover for Slides"
MEMBERS = ["Swayam Devendra Panchal (60018240013)", "Kawaljeet Singh Bharaj (60018240016)",
           "Jeevesh Bharat Bodhani (60018240096)", "Rishit Pankajkumar Lahoti (60018240101)"]
MENTOR = "Dr. Pratik Kanani"
COVER = {"ipd": 30, "title": 42, "sub": 30, "by": 36, "mentor": 46, "dept": 122}   # space before each block (pt)
ABBREVIATIONS = [
    ("AI", "Artificial Intelligence"), ("API", "Application Programming Interface"),
    ("CLASS", "Cognitive-Load-Aware Slide Segmentation"), ("CNF", "Chomsky Normal Form"),
    ("CYK", "Cocke–Younger–Kasami (parsing algorithm)"), ("DOCX", "Microsoft Word Open XML Document"),
    ("HMM", "Hidden Markov Model"), ("HTML", "HyperText Markup Language"),
    ("IDF", "Inverse Document Frequency"), ("IPD", "Innovative Product Development"),
    ("LLM", "Large Language Model"), ("LNCS", "Lecture Notes in Computer Science"),
    ("NLP", "Natural Language Processing"), ("OCR", "Optical Character Recognition"),
    ("OTP", "One-Time Password"), ("PDF", "Portable Document Format"), ("POS", "Part of Speech"),
    ("PPTX", "Microsoft PowerPoint Open XML Presentation"), ("PSF", "Pedagogical Slide Fitness"),
    ("PWA", "Progressive Web App"), ("REST", "Representational State Transfer"),
    ("SVG", "Scalable Vector Graphics"), ("UI", "User Interface"), ("WSD", "Word Sense Disambiguation"),
]


# ── small helpers ─────────────────────────────────────────────────────────────
def font(run, size=12, bold=False, underline=False, color=None):
    run.font.name, run.font.size, run.bold, run.underline = FONT, Pt(size), bold, underline
    rpr = run._element.get_or_add_rPr()
    rf = rpr.find(qn("w:rFonts"))
    if rf is None:
        rf = OxmlElement("w:rFonts")
        rpr.insert(0, rf)
    for a in ("w:ascii", "w:hAnsi", "w:cs", "w:eastAsia"):
        rf.set(qn(a), FONT)
    if color:
        run.font.color.rgb = RGBColor.from_string(color)
    return run


def para(doc, text="", size=12, bold=False, align=WD_ALIGN_PARAGRAPH.CENTER, before=0, after=0, underline=False,
         color=None, spacing=1.0):
    p = doc.add_paragraph()
    p.alignment = align
    pf = p.paragraph_format
    pf.space_before, pf.space_after, pf.line_spacing = Pt(before), Pt(after), spacing
    if text:
        font(p.add_run(text), size, bold, underline, color)
    return p


def page_break(doc):
    p = doc.add_paragraph()
    p.add_run().add_break(WD_BREAK.PAGE)
    return p


def field(run, instr):
    for kind, txt in (("begin", None), (None, instr), ("end", None)):
        if kind:
            fc = OxmlElement("w:fldChar")
            fc.set(qn("w:fldCharType"), kind)
            run._element.append(fc)
        else:
            it = OxmlElement("w:instrText")
            it.set(qn("xml:space"), "preserve")
            it.text = txt
            run._element.append(it)


def borders(table, size=6):
    pr = table._tbl.tblPr
    for old in pr.findall(qn("w:tblBorders")):
        pr.remove(old)
    b = OxmlElement("w:tblBorders")
    for edge in ("top", "left", "bottom", "right", "insideH", "insideV"):
        e = OxmlElement(f"w:{edge}")
        e.set(qn("w:val"), "single" if size else "nil")
        e.set(qn("w:sz"), str(size or 0))
        e.set(qn("w:color"), "000000")
        b.append(e)
    pr.append(b)


def leader_line(doc, label, page, indent=0.0, bold=False):
    p = para(doc, align=WD_ALIGN_PARAGRAPH.LEFT, after=3)
    p.paragraph_format.left_indent = Inches(indent)
    p.paragraph_format.tab_stops.add_tab_stop(Inches(6.27 - indent), WD_TAB_ALIGNMENT.RIGHT, WD_TAB_LEADER.DOTS)
    font(p.add_run(f"{label}\t{page}"), 12, bold)
    return p


# ── front matter ──────────────────────────────────────────────────────────────
def front_matter(doc, pages):
    """Builds the prescribed opening pages at the end of ``doc`` and returns the paragraphs that end each section."""
    ends = {}
    # Cover (format page 1) — sizes and positions measured from the format file
    p = para(doc)
    p.add_run().add_picture(str(HERE / "crest.png"), width=Inches(1.65))
    para(doc, "Innovative Product Development", 18.5, True, before=COVER["ipd"])
    para(doc, TITLE, 17.5, True, before=COVER["title"], spacing=1.1)
    para(doc, "Submitted in partial fulfillment of the requirements of ,", 16, before=COVER["sub"])
    para(doc, "Innovative Product Development-III  (Semester-V) in the", 16)
    para(doc, "Department of Artificial Intelligence (AI) and  Data Science.", 16)
    para(doc, "by", 22, before=COVER["by"])
    for m in MEMBERS:
        para(doc, m, 16)
    para(doc, "Mentor", 22, before=COVER["mentor"])
    para(doc, MENTOR, 20, True)
    ends["cover"] = para(doc, "Department of Artificial Intelligence & Data Science", 16, True, before=COVER["dept"], underline=True, color="1F3864")

    # Declaration (format page 2)
    para(doc, before=60)
    para(doc, "DECLARATION", 14, True, after=14)
    para(doc, "We declare that any and all sources utilized in the preparation of this report have been properly cited and "
              "referenced. The ideas, concepts, and research findings presented in this proposal are entirely our own, unless "
              "otherwise acknowledged and referenced. This report represents our genuine efforts to contribute to the field of "
              "Artificial Intelligence & data science Engineering and to advance scholarly knowledge in a meaningful and ethical "
              "manner", 12, align=WD_ALIGN_PARAGRAPH.JUSTIFY, spacing=1.5)
    para(doc, before=70)
    for i, m in enumerate(MEMBERS, 1):
        p = para(doc, f"{i}) {m}", 12, align=WD_ALIGN_PARAGRAPH.LEFT, after=4)
        p.paragraph_format.left_indent = Inches(2.7)
    para(doc, "Date :", 12, align=WD_ALIGN_PARAGRAPH.LEFT, before=80, after=8)
    para(doc, "Place : Mumbai", 12, align=WD_ALIGN_PARAGRAPH.LEFT)
    page_break(doc)

    # Certificate (format page 3)
    para(doc, "CERTIFICATE", 12, True, after=12)
    p = para(doc, align=WD_ALIGN_PARAGRAPH.JUSTIFY, spacing=1.5)
    font(p.add_run("This is to certify that, topic entitled “"), 12)
    font(p.add_run(TITLE), 12, True)
    font(p.add_run("” has been reviewed and evaluated by undersigned members, and is submitted as partial fulfillment of "
                   "Innovative Product Development III (Semester-V) in the Department of Artificial Intelligence (AI) and Data Science."), 12)
    para(doc, "_____________________________________", 12, before=90)
    para(doc, f"( {MENTOR})", 12, True, before=14)
    para(doc, "_____________________________________", 12, before=60)
    para(doc, "Examiner Name & Signature", 12, True, before=14)
    t = doc.add_table(rows=3, cols=2)
    borders(t, 0)
    t.alignment = WD_TABLE_ALIGNMENT.CENTER
    for r, (left, right, b) in enumerate([("____________________", "______________________", False),
                                          ("Dr.Pratik Kanani", "Dr. Hari Vasudevan", True),
                                          ("(I/c. HOD)", "(Principal)", False)]):
        for c, txt in enumerate((left, right)):
            cp = t.rows[r].cells[c].paragraphs[0]
            cp.alignment = WD_ALIGN_PARAGRAPH.CENTER
            cp.paragraph_format.space_before = Pt(70 if r == 0 else 10)
            font(cp.add_run(txt), 12, b)
    page_break(doc)

    # Table of Contents (format page 4)
    para(doc, "Table of Contents", 12, True, align=WD_ALIGN_PARAGRAPH.LEFT, after=12)
    leader_line(doc, "List of Tables", "i")
    leader_line(doc, "List of Figures", "ii")
    leader_line(doc, "Abbreviations", "iii")
    for level, label in pages["toc"]:
        if level == 1:                                   # the format lists the eleven main sections
            leader_line(doc, label, pages["page"].get(label, ""))
    ends["toc"] = doc.paragraphs[-1]

    # Lists (format page 5) — one page each, numbered i, ii, iii as in the contents
    para(doc, "List of Tables", 12, True, align=WD_ALIGN_PARAGRAPH.LEFT, after=10)
    for cap in pages["tables"]:
        leader_line(doc, cap, pages["page"].get(cap, ""))
    page_break(doc)
    para(doc, "List of Figures", 12, True, align=WD_ALIGN_PARAGRAPH.LEFT, after=10)
    for cap in pages["figures"]:
        lp = leader_line(doc, cap, pages["page"].get(cap, ""))
        lp.runs[0].text = ""
        num, rest = cap.split(":", 1)
        font(lp.add_run(num + ":"), 11, True)
        font(lp.add_run(rest + "\t" + str(pages["page"].get(cap, ""))), 11)
    page_break(doc)
    para(doc, "Abbreviations", 12, True, align=WD_ALIGN_PARAGRAPH.LEFT, after=10)
    t = doc.add_table(rows=0, cols=2)
    borders(t, 4)                                        # the format draws the abbreviations as a ruled table
    for a, m in ABBREVIATIONS:
        cells = t.add_row().cells
        font(cells[0].paragraphs[0].add_run(a), 11)
        font(cells[1].paragraphs[0].add_run(m), 11)
    for row in t.rows:
        row.cells[0].width, row.cells[1].width = Inches(1.6), Inches(4.6)
        for c in row.cells:
            c.paragraphs[0].paragraph_format.space_before = Pt(1)
            c.paragraphs[0].paragraph_format.space_after = Pt(1)
    lay = OxmlElement("w:tblLayout")
    lay.set(qn("w:type"), "fixed")
    t._tbl.tblPr.append(lay)
    for gc, w in zip(t._tbl.tblGrid.findall(qn("w:gridCol")), (1.6, 4.6)):
        gc.set(qn("w:w"), str(int(w * 1440)))
    ends["lists"] = para(doc)
    return ends


def section_break(par, kind="nextPage"):
    """Ends a section at ``par`` (the paragraph becomes the last paragraph of that section)."""
    pPr = par._p.get_or_add_pPr()
    sp = OxmlElement("w:sectPr")
    t = OxmlElement("w:type")
    t.set(qn("w:val"), kind)
    sp.append(t)
    pPr.append(sp)
    return sp


def page_setup(sp, top=1.6, numbering=None, start=None, border=False):
    for tag in ("w:pgSz", "w:pgMar", "w:pgNumType", "w:pgBorders"):
        for old in sp.findall(qn(tag)):
            sp.remove(old)
    sz = OxmlElement("w:pgSz")
    sz.set(qn("w:w"), "11906")
    sz.set(qn("w:h"), "16838")
    mar = OxmlElement("w:pgMar")
    for k, v in (("top", top), ("bottom", 0.9), ("left", 1.0), ("right", 1.0), ("header", 0.35), ("footer", 0.4), ("gutter", 0)):
        mar.set(qn(f"w:{k}"), str(int(v * 1440)))
    sp.append(sz)
    sp.append(mar)
    if numbering:
        nt = OxmlElement("w:pgNumType")
        nt.set(qn("w:fmt"), numbering)
        if start:
            nt.set(qn("w:start"), str(start))
        sp.append(nt)
    if border:
        pb = OxmlElement("w:pgBorders")
        pb.set(qn("w:offsetFrom"), "page")
        for edge in ("top", "left", "bottom", "right"):
            e = OxmlElement(f"w:{edge}")
            e.set(qn("w:val"), "single")
            e.set(qn("w:sz"), "36")
            e.set(qn("w:space"), "22")
            e.set(qn("w:color"), "000000")
            pb.append(e)
        sp.append(pb)


def set_header_footer(section, letterhead=True, page_no=False):
    section.header.is_linked_to_previous = False
    section.footer.is_linked_to_previous = False
    for part in (section.header, section.footer):
        for p in list(part.paragraphs):
            p._element.getparent().remove(p._element)
    hp = section.header.add_paragraph()
    hp.alignment = WD_ALIGN_PARAGRAPH.CENTER
    if letterhead:
        hp.add_run().add_picture(str(HERE / "letterhead_naac.png"), width=Inches(6.0))
    fp = section.footer.add_paragraph()
    fp.alignment = WD_ALIGN_PARAGRAPH.CENTER
    if page_no:
        field(font(fp.add_run(), 12), "PAGE")


# ── body ──────────────────────────────────────────────────────────────────────
def style_body(doc):
    for name, size, bold, align in (("Normal", 12, False, WD_ALIGN_PARAGRAPH.JUSTIFY), ("Body Text", 12, False, WD_ALIGN_PARAGRAPH.JUSTIFY),
                                    ("First Paragraph", 12, False, WD_ALIGN_PARAGRAPH.JUSTIFY), ("Compact", 12, False, WD_ALIGN_PARAGRAPH.JUSTIFY),
                                    ("Heading 1", 14, True, WD_ALIGN_PARAGRAPH.LEFT), ("Heading 2", 12, True, WD_ALIGN_PARAGRAPH.LEFT),
                                    ("Heading 3", 12, True, WD_ALIGN_PARAGRAPH.LEFT), ("Image Caption", 12, True, WD_ALIGN_PARAGRAPH.CENTER),
                                    ("Table Caption", 12, True, WD_ALIGN_PARAGRAPH.CENTER), ("Captioned Figure", 12, False, WD_ALIGN_PARAGRAPH.CENTER),
                                    ("Block Text", 12, False, WD_ALIGN_PARAGRAPH.JUSTIFY), ("Bibliography", 12, False, WD_ALIGN_PARAGRAPH.JUSTIFY)):
        try:
            st = doc.styles[name]
        except KeyError:
            continue
        st.font.name, st.font.size, st.font.bold = FONT, Pt(size), bold
        st.font.italic = False
        st.font.color.rgb = RGBColor(0, 0, 0)
        rpr = st.element.get_or_add_rPr()
        rf = rpr.find(qn("w:rFonts"))
        if rf is None:
            rf = OxmlElement("w:rFonts")
            rpr.insert(0, rf)
        for a in ("w:ascii", "w:hAnsi", "w:cs", "w:eastAsia"):
            rf.set(qn(a), FONT)
        for a in ("w:asciiTheme", "w:hAnsiTheme", "w:cstheme", "w:eastAsiaTheme"):
            if rf.get(qn(a)) is not None:
                del rf.attrib[qn(a)]
        pf = st.paragraph_format
        pf.alignment = align
        pf.line_spacing = 1.15 if not name.startswith("Heading") else 1.0
        pf.space_after = Pt(6)
        if name.startswith("Heading"):
            pf.space_before, pf.space_after, pf.keep_with_next = Pt(12 if name != "Heading 1" else 0), Pt(6), True
        if name == "Heading 1":
            pf.page_break_before = True
        if name in ("Table Caption", "Captioned Figure"):    # caption above its table, figure above its caption
            pf.keep_with_next = True
    for t in doc.tables:
        borders(t, 6)
        t.alignment = WD_TABLE_ALIGNMENT.CENTER
        pr = t._tbl.tblPr
        for old in pr.findall(qn("w:tblW")):
            pr.remove(old)
        tw = OxmlElement("w:tblW")
        tw.set(qn("w:w"), "5000")
        tw.set(qn("w:type"), "pct")
        pr.append(tw)
        trPr = t.rows[0]._tr.get_or_add_trPr()
        if trPr.find(qn("w:tblHeader")) is None:
            h = OxmlElement("w:tblHeader")
            h.set(qn("w:val"), "true")
            trPr.append(h)
        for cell in t.rows[0].cells:
            for p in cell.paragraphs:
                for r in p.runs:
                    r.bold = True
        for row in t.rows:
            for cell in row.cells:
                for p in cell.paragraphs:
                    p.alignment = WD_ALIGN_PARAGRAPH.LEFT
                    p.paragraph_format.space_after = Pt(0)
                    for r in p.runs:
                        r.font.size = Pt(11)
                        r.font.name = FONT
        fit_columns(t)
        short = len(t.rows) <= 16
        for i, row in enumerate(t.rows):                # a row never breaks across pages; short tables stay whole
            trPr = row._tr.get_or_add_trPr()
            if trPr.find(qn("w:cantSplit")) is None:
                cs = OxmlElement("w:cantSplit")
                cs.set(qn("w:val"), "true")
                trPr.append(cs)
            if short and i < len(t.rows) - 1:
                for cell in row.cells:
                    for p in cell.paragraphs:
                        p.paragraph_format.keep_with_next = True
    # the sentence that introduces a display equation stays with it
    for p in doc.paragraphs:
        if p._p.find(".//" + qn("m:oMathPara")) is not None:
            prev = p._p.getprevious()
            if prev is not None and prev.tag == qn("w:p"):
                from docx.text.paragraph import Paragraph
                Paragraph(prev, p._parent).paragraph_format.keep_with_next = True


def fit_columns(table, avail=6.27):
    """Column widths from the text: every column is wide enough for its longest word, and the rest of the line
    goes to the columns that hold the most text. Stops narrow columns breaking words ("Illustration s")."""
    rows = [[c.text for c in r.cells] for r in table.rows]
    n = len(rows[0])
    size = 11.0
    def need(sz):
        em = sz / 72 * 0.56
        return [max(len(w) for r in rows for w in (r[c].split() or [""])) * em * (1.08 if any(rows[0][c]) else 1) + 0.17
                for c in range(n)]
    mins = need(size)
    while sum(mins) > avail and size > 9.5:
        size -= 0.5
        mins = need(size)
    text = [sum(len(r[c]) for r in rows[1:]) / max(1, len(rows) - 1) for c in range(n)]
    spare = max(0.0, avail - sum(mins))
    want = [max(0.0, t * size / 72 * 0.5 - m) for t, m in zip(text, mins)]
    tot = sum(want) or 1.0
    widths = [m + spare * w / tot for m, w in zip(mins, want)]
    if not sum(want):
        widths = [m + spare / n for m in mins]
    pr = table._tbl.tblPr
    for old in pr.findall(qn("w:tblLayout")):
        pr.remove(old)
    lay = OxmlElement("w:tblLayout")
    lay.set(qn("w:type"), "fixed")
    pr.append(lay)
    for old in pr.findall(qn("w:tblW")):
        pr.remove(old)
    tw = OxmlElement("w:tblW")
    tw.set(qn("w:w"), str(int(sum(widths) * 1440)))
    tw.set(qn("w:type"), "dxa")
    pr.append(tw)
    for gc, w in zip(table._tbl.tblGrid.findall(qn("w:gridCol")), widths):
        gc.set(qn("w:w"), str(int(w * 1440)))
    for r in table.rows:
        for c, w in zip(r.cells, widths):
            c.width = Inches(w)
            for p in c.paragraphs:
                for run in p.runs:
                    run.font.size = Pt(size)


def insert_images_after(doc, marker, images, width=6.2):
    for p in doc.paragraphs:
        if p.text.strip() == marker:
            anchor = p
            for i, img in enumerate(images):
                np_ = doc.add_paragraph()
                np_.alignment = WD_ALIGN_PARAGRAPH.CENTER
                np_.add_run().add_picture(str(img), width=Inches(width))
                if i < len(images) - 1:
                    np_.add_run().add_break(WD_BREAK.PAGE)
                anchor._p.addnext(np_._p)
                anchor = np_
            p._p.getparent().remove(p._p)
            return


def plagiarism_box(doc):
    for p in doc.paragraphs:
        if p.text.strip() == "PLAGIARISM-PLACEHOLDER":
            t = doc.add_table(rows=1, cols=1)
            borders(t, 12)
            c = t.rows[0].cells[0]
            c.width = Inches(6.2)
            cp = c.paragraphs[0]
            cp.alignment = WD_ALIGN_PARAGRAPH.CENTER
            cp.paragraph_format.space_before, cp.paragraph_format.space_after = Pt(150), Pt(150)
            font(cp.add_run("Plagiarism Report\n(attach the similarity report here — similarity must be less than 10%)"), 14, True)
            p._p.addnext(t._tbl)
            p.text = ""
            p.add_run().add_break(WD_BREAK.PAGE)          # the report itself goes on its own page
            return


def assemble(pages):
    body = HERE / "body.md"
    tmp = HERE / "_body.docx"
    subprocess.run([PANDOC, str(body), "-o", str(tmp), "--reference-doc", str(HERE.parent / "report" / "reference.docx")],
                   cwd=HERE, check=True)
    doc = Document(str(tmp))
    style_body(doc)
    # page breaks written as HTML comments in the markdown are dropped by pandoc: break before the placeholders instead
    plagiarism_box(doc)
    insert_images_after(doc, "IEEE-PAGES", sorted(HERE.glob("img/ieee_*.png"), key=lambda p: int(re.findall(r"\d+", p.stem)[0])), 6.0)
    insert_images_after(doc, "DIARY-PAGES", sorted(HERE.glob("img/diary_m*.png"), key=lambda p: int(re.findall(r"\d+", p.stem)[0])), 6.0)
    for p in doc.paragraphs:                          # each appendix part starts on its own page
        if p.style.name == "Heading 2" and re.match(r"^b\.\s", p.text):
            p.paragraph_format.page_break_before = True
        if p.style.name == "Heading 2" and re.match(r"^c\.\s", p.text):
            brk = doc.add_paragraph()
            brk.add_run().add_break(WD_BREAK.PAGE)
            brk.paragraph_format.space_after = Pt(0)
            p._p.addprevious(brk._p)

    first = doc.element.body[0]
    n_before = len(doc.element.body)
    ends = front_matter(doc, pages)
    new = list(doc.element.body)[n_before - 1:-1]     # everything appended (before the final sectPr)
    for el in new:
        first.addprevious(el)

    s_cover = section_break(ends["cover"])
    s_front = section_break(ends["toc"])
    s_lists = section_break(ends["lists"])
    page_setup(s_cover, top=0.45, border=True)
    page_setup(s_front, top=1.6)
    page_setup(s_lists, top=1.6, numbering="lowerRoman", start=1)
    page_setup(doc.sections[-1]._sectPr, top=1.6, numbering="decimal", start=1)
    secs = doc.sections
    set_header_footer(secs[0], letterhead=False, page_no=False)
    set_header_footer(secs[1], letterhead=True, page_no=False)
    set_header_footer(secs[2], letterhead=True, page_no=True)
    set_header_footer(secs[3], letterhead=True, page_no=True)
    out = HERE / f"{OUT}.docx"
    doc.save(str(out))
    tmp.unlink(missing_ok=True)
    subprocess.run([SOFFICE, "--headless", "--convert-to", "pdf", "--outdir", str(HERE), str(out)], capture_output=True, timeout=300)
    return out, HERE / f"{OUT}.pdf"


def outline():
    s = (HERE / "body.md").read_text()
    toc = [(len(m.group(1)), m.group(2).strip()) for m in re.finditer(r"^(#{1,2}) (.+)$", s, re.M)]
    tables = re.findall(r"^Table: (Table \d+: .+)$", s, re.M)
    figures = re.findall(r"!\[(Figure \d+: [^\]]+)\]", s)
    return toc, tables, figures


def locate(pdf_path, labels):
    """Body page number (1 = page of '1. Abstract') where each heading or caption first appears."""
    d = fitz.open(str(pdf_path))
    texts = [re.sub(r"\s+", " ", p.get_text()) for p in d]
    start = next(i for i, t in enumerate(texts) if re.search(r"\b1\. Abstract\b", t) and "Table of Contents" not in t)
    found = {}
    for label in labels:
        key = re.sub(r"\s+", " ", label)[:60]
        for i in range(start, len(texts)):
            if key in texts[i]:
                found[label] = str(i - start + 1)
                break
    return found


def main():
    toc, tables, figures = outline()
    pages = {"toc": toc, "tables": tables, "figures": figures, "page": {}}
    _, pdf = assemble(pages)                                   # pass 1: placeholder numbers
    pages["page"] = locate(pdf, [t for _, t in toc] + tables + figures)
    docx_path, pdf = assemble(pages)                           # pass 2: real numbers
    check = locate(pdf, [t for _, t in toc] + tables + figures)
    moved = {k: (v, check.get(k)) for k, v in pages["page"].items() if check.get(k) != v}
    print("built", docx_path.name, pdf.name, "| pages:", len(fitz.open(str(pdf))), "| entries that moved after pass 2:", moved or "none")


if __name__ == "__main__":
    main()
