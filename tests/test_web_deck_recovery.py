"""The web deck always loads: the saved (edited) copy wins over the job's first build, and a web deck whose build
failed while the PowerPoint was saved is rebuilt from the stored slides instead of 404-ing for ever."""
import json

import pytest


@pytest.fixture()
def lib(tmp_path, monkeypatch):
    from learnova.storage import deck_library as dl

    monkeypatch.setattr(dl, "DATA_DIR", tmp_path)
    d = tmp_path / "users" / "u1" / "deck1"
    d.mkdir(parents=True)
    (d / dl.META_FILE).write_text(json.dumps({"id": "deck1", "title": "Lecture", "theme_id": "auto"}))
    (d / dl.EDIT_FILE).write_text(json.dumps({"slides": [{"title": "Edited title", "bullets": ["a point"]}]}))
    (d / dl.PPTX_FILE).write_bytes(b"PK-pptx")
    return dl, d


def _api():
    import apps.api.main as m

    return m


def test_saved_copy_beats_the_job_copy(lib):
    dl, d = lib
    (d / dl.HTML_FILE).write_bytes(b"<html>edited</html>")
    assert _api()._deck_artifact("u1", "deck1", "html", fallback=b"<html>old</html>") == b"<html>edited</html>"


def test_job_copy_is_used_when_nothing_is_saved(lib):
    dl, d = lib
    (d / dl.PPTX_FILE).unlink()
    assert _api()._deck_artifact("u1", "deck1", "pptx", fallback=b"PK-job") == b"PK-job"


def test_missing_web_deck_is_rebuilt_and_kept(lib, monkeypatch):
    dl, d = lib
    from learnova.storage import deck_edit

    calls = []

    def fake_rebuild(slides, **kw):
        calls.append((slides, kw))
        return {"html_bytes": b"<html>rebuilt</html>", "pptx_bytes": None}

    monkeypatch.setattr(deck_edit, "rebuild", fake_rebuild)
    out = _api()._deck_artifact("u1", "deck1", "html")
    assert out == b"<html>rebuilt</html>"
    assert calls and calls[0][0][0]["title"] == "Edited title" and calls[0][1]["build_pptx"] is False
    assert (d / dl.HTML_FILE).read_bytes() == b"<html>rebuilt</html>"      # kept, so the next open is instant


def test_failed_rebuild_returns_none_not_a_crash(lib, monkeypatch):
    from learnova.storage import deck_edit

    def boom(*a, **k):
        raise RuntimeError("renderer crashed")

    monkeypatch.setattr(deck_edit, "rebuild", boom)
    assert _api()._deck_artifact("u1", "deck1", "html") is None


def test_unknown_deck_is_not_rebuilt(lib):
    assert _api()._deck_artifact("u1", "nodeck", "html") is None
