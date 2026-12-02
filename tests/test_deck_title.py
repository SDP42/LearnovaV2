"""Deck titles from file names and document headings (real test-file names; see data/samples)."""
from learnova.parsers.markdown_converter import promote_bold_headings
from learnova.pipeline.orchestrator import deck_title

WSD_MD = "## Corpus\nA corpus is ...\n**WSD**\nWord Sense Disambiguation (WSD) is the task ...\n## Evaluation of WSD\n"


def test_bare_acronym_is_spelled_out_not_first_heading():
    assert deck_title("wsd.docx", WSD_MD) == "Word Sense Disambiguation"
    assert deck_title("wsd notes (3).pdf", WSD_MD) == "Word Sense Disambiguation"


def test_lowercase_file_name_keeps_its_words_with_acronyms():
    md = "## Enter Years of Experience: 2.5\n## Predicted_ans=-3.44\n"
    assert deck_title("ml_lab_linear_regression.pdf", md) == "ML Lab Linear Regression"


def test_generic_name_uses_first_real_heading():
    md = "## MODULE 4\n## SEMANTIC ANALYSIS\n## Lexical semantics\n"
    assert deck_title("Module 5 lecture slides (3).pdf", md) == "Semantic Analysis"


def test_stub_heading_is_not_a_title():
    md = "## The Lesk\n## What we will cover today\n## Where Lesk fits among WSD methods\n"
    assert deck_title("lesk_lecture.pptx", md) == "Lesk Lecture"


def test_topic_word_plus_generic_words_uses_dominant_phrase():
    md = "## Steps\nThe Lesk algorithm compares glosses. The Lesk algorithm is old.\nLesk algorithm variants exist.\n"
    assert deck_title("lesk_slides.pptx", md) == "Lesk Algorithm"


def test_download_copy_and_numbering_removed():
    assert deck_title("1. Introduction to ML_Bias and Variance.pptx", "") == "Introduction to ML Bias and Variance"
    assert deck_title("Syntax analysis_part 2.pdf", "## Syntax\n") == "Syntax Analysis Part 2"


def test_bold_line_becomes_section_and_entities_decoded():
    md = promote_bold_headings("## Corpus\ntext\n**WSD**\nmore\n### **Supervised Methods**\ntwo types &amp;minsu;\n")
    assert "## WSD" in md.splitlines()
    assert "### Supervised Methods" in md.splitlines()
    assert "two types −" in md
    assert "**A corpus** is a set." in promote_bold_headings("**A corpus** is a set.")       # bold lead-in stays text
