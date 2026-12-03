"""A PowerPoint read through its PDF render gets back what the render lost: words in a text box hanging off the
slide, and paragraphs the render ran together. Slides pasted twice are kept once."""
from pptx import Presentation
from pptx.util import Inches, Pt

from learnova.parsers.pptx_reconcile import drop_repeats, reconcile


def _deck(tmp_path):
    prs = Presentation()
    s = prs.slides.add_slide(prs.slide_layouts[5])
    s.shapes.title.text = "QUICK SORT"
    tb = s.shapes.add_textbox(Inches(5.5), Inches(2), Inches(7.5), Inches(3))      # runs off the right edge
    tf = tb.text_frame
    tf.text = "choose a pivot element"
    for line in ["partition: smaller to the left, bigger to the right",
                 "worst O(n^2) when pivot is always smallest/largest"]:
        tf.add_paragraph().text = line
    s2 = prs.slides.add_slide(prs.slide_layouts[1])
    s2.shapes.title.text = "BUBBLE SORT"
    tf = s2.placeholders[1].text_frame
    tf.text = "Bubble sort compares adjacent elements and swaps them if they are"
    tf.add_paragraph().text = "in the wrong order"
    tf.add_paragraph().text = "Bubble sort compares adjacent elements and swaps them if they are"   # pasted twice
    p = tmp_path / "d.pptx"
    prs.save(p)
    return str(p)


def test_clipped_and_run_together_text_comes_back_from_the_file(tmp_path):
    pages = [
        {"kind": "content", "title": "QUICK SORT", "tables": [], "items": [
            {"level": 0, "text": "choose a pivot element partition: smaller to the right worst O(n^2) w smallest/largest"}]},
        {"kind": "content", "title": "BUBBLE SORT", "tables": [], "items": [
            {"level": 0, "text": "Bubble sort compares adjacent elements and swaps them if they are in the wrong order"}]},
    ]
    assert reconcile(pages, _deck(tmp_path)) >= 1
    quick = [i["text"] for i in pages[0]["items"]]
    assert quick == ["choose a pivot element", "partition: smaller to the left, bigger to the right",
                     "worst O(n^2) when pivot is always smallest/largest"]
    # the author's mid-sentence Enter is joined again and the pasted repeat dropped
    assert [i["text"] for i in pages[1]["items"]] == ["Bubble sort compares adjacent elements and swaps them if they are in the wrong order"]


def test_page_count_mismatch_changes_nothing(tmp_path):
    pages = [{"kind": "content", "title": "x", "tables": [], "items": [{"level": 0, "text": "y"}]}]
    assert reconcile(pages, _deck(tmp_path)) == 0 and pages[0]["items"][0]["text"] == "y"


def test_a_slide_pasted_twice_is_kept_once():
    page = {"kind": "content", "title": "BUBBLE SORT", "tables": [], "items": [{"level": 0, "text": "a point here"}]}
    pages = [page, dict(page), {"kind": "content", "title": "Next", "tables": [], "items": [{"level": 0, "text": "z w"}]}]
    assert drop_repeats(pages) == 1 and [p["title"] for p in pages] == ["BUBBLE SORT", "Next"]
