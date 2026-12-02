"""A Colab notebook printed to PDF (data/samples/ml_lab_linear_regression.pdf) is read cell by cell."""
import pathlib

import pytest

from learnova.parsers.notebook_pdf import _is_code_line, _short_output, is_notebook_pdf, notebook_to_markdown

ROOT = pathlib.Path(__file__).resolve().parent.parent
NOTEBOOK = ROOT / "data" / "samples" / "ml_lab_linear_regression.pdf"
SLIDES = ROOT / "data" / "samples" / "nlp_module4_pos_tagging.pdf"


def test_code_and_output_lines():
    for code in ("import numpy as np", "errors=0", "X = np.array([2, 3])", "df.head()", "predicted", "for i in range(3):"):
        assert _is_code_line(code), code
    for out in ("Slope = 2.333333333333334", "Mean of X = 6.0", "Enter a value:  2", "42.0", "[-3.4444,"):
        assert not _is_code_line(out), out


def test_long_number_list_is_shortened():
    out = _short_output(["[-3.4444,", "-1.1111,", "1.2222,", "3.5555,", "5.8888,", "8.2221,", "10.5554]"])
    assert len(out) == 1 and out[0].endswith("(7 values)")


@pytest.mark.skipif(not NOTEBOOK.exists(), reason="sample notebook missing")
def test_notebook_sections_code_tables_and_plots():
    assert is_notebook_pdf(str(NOTEBOOK))
    r = notebook_to_markdown(str(NOTEBOOK))
    md = r["markdown"]
    heads = [l[3:] for l in md.splitlines() if l.startswith("## ")]
    assert "Enter Years of Experience: 2.5" not in heads                 # printed output is never a heading
    assert "Loading the dataset" in heads
    assert "    new_value=-3.4444 + 2.3333*(i)" in md.splitlines()       # loop body keeps its indentation
    assert "| YearsExperience | Salary |" in md                          # df.head() rebuilt as a table
    assert len(r["assets"]) >= 3 and all(a["unit_title"] for a in r["assets"])


@pytest.mark.skipif(not SLIDES.exists(), reason="sample slides missing")
def test_slide_pdf_is_not_a_notebook():
    assert not is_notebook_pdf(str(SLIDES))
