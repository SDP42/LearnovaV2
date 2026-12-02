"""Download headers survive any deck title (a curly quote in the title once made the preview spin forever)."""
from apps.api.main import _artifact_response, _disposition
from learnova.ai.assist import clean_improved_prompt


def test_unicode_title_download_is_ok():
    r = _artifact_response(b"<html></html>", "html", "Rewrite of User’s Request – Lösungen")
    assert r.status_code == 200
    r.headers["content-disposition"].encode("latin-1")          # must not raise
    assert "filename*=UTF-8''" in _disposition("café.pptx")


def test_improved_prompt_has_no_preamble_or_markdown():
    out = clean_improved_prompt("**Rewrite of User’s Request for an AI Presentation Maker**\n\n**Global Electricity Mix**\n- Coal")
    assert out.splitlines()[0] == "Global Electricity Mix"
    assert "**" not in out
