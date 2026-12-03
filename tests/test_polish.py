from learnova.pipeline.polish import merge_thin_parts, polish_deck, retitle


def _e(title, bullets, layout="MINIMAL_TEXT"):
    return {"original": {"text": " ".join(bullets)}, "improved": {"layout_type": layout, "title": title, "bullets": bullets}}


def test_titles_are_cleaned_and_generic_ones_become_claims():
    d = [_e("INTRODUCTION", ["Parsing is the task of recovering the structure of a sentence from its words."]), _e("•POS TAGGING", ["x y z w"]),
         _e("Features Features", ["a b c d"]), _e("Checkpoint 1", ["q"], "QUIZ")]
    retitle(d)
    assert d[0]["improved"]["title"].startswith("Parsing is the task")
    assert d[1]["improved"]["title"] == "POS tagging" and d[2]["improved"]["title"] == "Features" and d[3]["improved"]["title"] == "Checkpoint 1"


def test_thin_continuations_merge_and_renumber():
    d = [_e("Ambiguity (1/3)", ["Some strings have many parses."]), _e("Ambiguity (2/3)", ["Choose the likeliest one."]), _e("Ambiguity (3/3)", ["x " * 40], "MINIMAL_TEXT")]
    d[2]["improved"]["bullets"] = ["word " * 30]
    assert merge_thin_parts(d) == 1 and len(d) == 2
    assert [e["improved"]["title"] for e in d] == ["Ambiguity (1/2)", "Ambiguity (2/2)"]
    assert polish_deck([_e("A", ["one two three four"])])["merged_thin"] == 0


def test_source_contents_slide_becomes_the_agenda_unrewritten():
    from learnova.pipeline.enrich import mark_source_agenda

    e = [{"improved": {"title": "CONTENTS", "bullets": ["What is sorting", "Bubble sort", "Merge sort"]}}]
    assert mark_source_agenda(e) == 1
    imp = e[0]["improved"]
    assert imp["is_agenda"] and imp["title"] == "Agenda"
    assert [s["label"] for s in imp["visual_data"]["data"]["stages"]] == ["What is sorting", "Bubble sort", "Merge sort"]


def test_ai_explanation_is_not_added_as_points_to_structured_slides():
    from learnova.pipeline.orchestrator import _plain_prose

    assert _plain_prose({}, ["Merge sort is stable", "It needs extra memory"])
    assert not _plain_prose({}, ["T(n) = 2T(n/2) + n", "so T(n) = O(n log n)"])          # a derivation
    assert not _plain_prose({}, ["Step 1: pick a pivot", "Step 2: partition"])           # numbered steps
    assert not _plain_prose({"is_agenda": True}, ["Bubble sort", "Merge sort"])


def test_part_titles_drop_generic_topics_and_never_trail_off():
    from learnova.pipeline.polish import _first_claim, _join

    assert _join("INTRODUCTION", "sorting is used in databases") == "Sorting is used in databases"
    claim = _first_claim({"bullets": ["Sorting is the process of arranging the elements of a list or array in a particular order"]})
    assert claim == "Sorting is the process of arranging the elements of a list" and "…" not in claim


def test_agenda_joined_into_one_line_is_split_back():
    from learnova.pipeline.enrich import mark_source_agenda

    e = [{"original": {"text": "- what is sorting\n- bubble sort\n- merge sort\n- quick sort"},
          "improved": {"title": "CONTENTS", "bullets": ["what is sorting, bubble sort, merge sort, quick sort"]}}]
    assert mark_source_agenda(e) == 1
    assert [s["label"] for s in e[0]["improved"]["visual_data"]["data"]["stages"]] == ["What is sorting", "Bubble sort", "Merge sort", "Quick sort"]


def test_key_takeaways_labels_are_clean():
    from learnova.pipeline.enrich import summary_slide

    def e(title, bullets, takeaway=""):
        return {"original": {"text": "\n".join(bullets)}, "improved": {"title": title, "bullets": bullets, "takeaway": takeaway}}

    entries = [
        e("INTRODUCTION", ["Sorting is the process of arranging the elements of a list or array in a particular order which can be ascending"]),
        e("BUBBLE SORT", ["repeatedly compares adjacent elements and swaps them"]),
        e("Algorithm of selection sort", ["Step 1 : set MIN to location 0", "Step 2 : search the minimum"],
          takeaway="Selection sort finds the minimum and swaps it into place."),
    ]
    assert summary_slide(entries) == 1
    lines = entries[-1]["improved"]["bullets"]
    assert lines[0].startswith("Sorting: Sorting is the process") and "…" not in lines[0]
    assert lines[1].startswith("Bubble sort: ")
    assert lines[2] == "Selection sort: Selection sort finds the minimum and swaps it into place."


def test_steps_only_slide_gives_no_takeaway_line():
    from learnova.pipeline.enrich import _lead

    assert _lead({"improved": {"bullets": ["Step 1 : set MIN to location 0", "Step 2 : search the minimum"]}}) == ""


def test_bare_label_is_not_a_residual_note():
    from learnova.rendering.deck_director import _residual_notes

    assert _residual_notes("Example:", {"items": []}) == []
