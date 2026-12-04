from learnova.pipeline.enrich import agenda_slide


def _e(title, section=None):
    imp = {"layout_type": "MINIMAL_TEXT", "title": title, "bullets": ["x"]}
    if section:
        imp["section"] = section
    return {"original": {"text": title}, "improved": imp}


def test_agenda_skips_placeholders_and_split_parts():
    entries = [_e("a", "Slide 1"), _e("b", "Slide 1: Before Newton"), _e("c", "Introduction to Force"),
               _e("d", "Introduction to Force: The SI unit of force"), _e("e", "First Law of Motion"),
               _e("f", "Momentum"), _e("g", "Second Law of Motion"), _e("h", "Third Law of Motion")]
    assert agenda_slide(entries) == 1
    assert entries[0]["improved"]["bullets"] == ["Introduction to Force", "First Law of Motion", "Momentum",
                                                 "Second Law of Motion", "Third Law of Motion"]


def test_agenda_keeps_a_colon_title_without_parent():
    entries = [_e("a", "Unit 1: Forces"), _e("b", "Momentum"), _e("c", "Energy"), _e("d", "Power")]
    assert agenda_slide(entries) == 1
    assert entries[0]["improved"]["bullets"][0] == "Unit 1: Forces"
