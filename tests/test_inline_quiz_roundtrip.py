"""The web app draws checkpoints at the foot of a content slide (inline quizzes). They must survive saving and editing,
and appear in the quiz bank and flashcards; slides that only organise the deck are not turned into flashcards."""
from learnova.export import study_pack as sp
from learnova.rendering.deck_payload import editable_to_final_deck, payload_to_editable, slides_payload

Q = {"index": 1, "question": "What does the Calvin cycle build?", "options": ["Glucose", "Oxygen", "Water", "Light"],
     "correct": "A", "explanation": "It fixes CO2 into sugar.", "difficulty": "recall"}


def _deck():
    return [
        {"original": {"text": "a"}, "improved": {"title": "Agenda", "bullets": ["Light reactions", "Calvin cycle"]}},
        {"original": {"text": "b"}, "improved": {"title": "The Calvin cycle builds glucose from carbon dioxide",
                                                 "bullets": ["It uses ATP and NADPH from the light reactions"], "inline_quiz": Q}},
    ]


def test_inline_quiz_survives_save_and_edit():
    payload = slides_payload(_deck())
    assert payload[1]["inline_quiz"]["question"] == Q["question"]
    editable = payload_to_editable(payload)
    assert editable[1]["inline_quiz"] == Q
    rebuilt = editable_to_final_deck(editable)
    assert rebuilt[1]["improved"]["inline_quiz"] == Q


def test_quiz_bank_and_flashcards_include_inline_questions():
    payload = slides_payload(_deck())
    bank = sp.quiz_bank(payload)
    assert [q["question"] for q in bank] == [Q["question"]] and bank[0]["slide"] == 2
    cards = sp.flashcards(payload)
    fronts = [c[0] for c in cards]
    assert Q["question"] in fronts
    assert not any(f.startswith("Explain: Agenda") for f in fronts)


def test_pronoun_sentences_are_not_definition_cards():
    slides = [{"title": "Photosynthesis basics", "bullets": ["It occurs in chloroplasts and is driven by light energy from the sun",
                                                             "Chlorophyll is the green pigment that absorbs red and blue light"]}]
    fronts = [c[0] for c in sp.flashcards(slides)]
    assert "What is Chlorophyll?" in fronts and not any(f.startswith("What is It") for f in fronts)


def test_edit_rebuild_keeps_inline_quizzes_in_the_quiz_list(monkeypatch):
    from learnova.storage import deck_edit

    editable = payload_to_editable(slides_payload(_deck()))
    out = deck_edit.rebuild(editable, title="Photosynthesis", build_pptx=False)
    assert [q["question"] for q in out["quizzes"]] == [Q["question"]]
