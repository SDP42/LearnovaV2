"""Regressions found on the real test files (Dec 2026): split-part titles, meta titles, set formulas, letter-spaced
kickers and empty table takeaways."""
from learnova.ai.assist import is_meta_title
from learnova.parsers.slide_pdf import _untrack
from learnova.pipeline.polish import name_parts, tidy_titles
from learnova.visuals.engine import _formula, takeaway_for


def _slide(title, bullets=(), text=""):
    return {"improved": {"title": title, "bullets": list(bullets)}, "original": {"text": text}}


def _titles(entries):
    return [e["improved"]["title"] for e in entries]


def test_no_counter_or_continued_titles_remain():
    deck = [
        _slide("Tag set for English (1/3)", ["Nouns name things"]),
        _slide("Tag set for English (2/3): Adj", ["Adjectives: describe nouns such as big"]),
        _slide("Tag set for English (3/3)", [], "| Word | POS Category |\n|---|---|\n| Our | Pronoun |\n| From | Preposition |"),
        _slide("Example (continued)", []),
    ]
    name_parts(deck)
    titles = _titles(deck)
    assert not any("(" in t and "/" in t for t in titles)
    assert not any("continued" in t.lower() for t in titles)
    assert titles[0] == "Tag set for English"
    assert titles[1] == "Tag set for English: Adjectives"
    assert titles[2] == "Tag set for English: Word and POS Category"   # a table part is named by its columns
    assert titles[3] == "Example"                                      # nothing to name it by: the topic name


def test_one_word_fragment_is_not_a_part_name():
    deck = [_slide("Gradient descent (1/2)", ["x"]), _slide("Gradient descent (2/2)", ["(for fixed, this is a function of x)"])]
    name_parts(deck)
    assert _titles(deck)[1] == "Gradient descent"


def test_header_row_and_fragment_titles_are_tidied():
    deck = [_slide("Spam detection"), _slide("Features | Weight (Not Spam)"),
            _slide("sample of text or speech. The items can be phonemes, syllables, letters, words or")]
    tidy_titles(deck)
    t = _titles(deck)
    assert t[1] == "Features and Weight (Not Spam)"
    assert not t[2][:1].islower() and ". " not in t[2]


def test_meta_titles_are_recognised():
    assert is_meta_title("POS Type slide explains verb forms and their tense or aspect")
    assert is_meta_title("The syllabus outlines key supervised learning techniques")
    assert not is_meta_title("Word sense disambiguation selects the correct meaning from context")


def test_set_formula_kept_whole():
    assert _formula("Remember: V = {fish, smoked, line, haul, guitar, jazz} Choosing a class") == "V = {fish, smoked, line, haul, guitar, jazz}"
    assert _formula("F = ma gives the force") == "F = ma"
    assert _formula("x = (a + b, c") == ""                             # unbalanced: not a formula


def test_letter_spaced_kicker_rejoined():
    assert _untrack("P A R T  1  ·  T H E  S T O R Y") == "PART 1 · THE STORY"
    assert _untrack("x = a + b") == "x = a + b"
    assert _untrack("I am a cat") == "I am a cat"


def test_table_takeaway_is_not_a_row_count():
    assert takeaway_for("COMPARE_TABLE", {"kind": "table", "rows": [["X 1", "5"]] * 4, "headers": ["X 1", "5"]}) == ""
    assert takeaway_for("STAT_TILES", {"tiles": [{"value": "3", "label": "p a r t · w"}]}) == ""


def test_a_sentence_split_onto_its_own_bullet_is_rejoined():
    from learnova.parsers.slide_pdf import _broken_off

    assert _broken_off("changes a smaller number of tags (some of which might be previously", "changed tags)")
    assert _broken_off("to understand sentences, paragraphs, or whole documents,", "by analyzing their structure")
    assert not _broken_off("Tagging is hard.", "because words are ambiguous")          # the first one is finished
    assert not _broken_off("A → a, or", "terminal symbol")                              # grammar rules stay apart
    assert not _broken_off("Now choose the", "drinkv")                                   # a lone diagram label
    assert not _broken_off("“drink” and “milk” and", "compute node with")                # two label fragments
    assert not _broken_off("Types of", "Nouns")                                          # a capital starts a new point
