"""Soft-masked PDF images: drop shadows are skipped, masked line art is flattened onto white (never a black box)."""
import io

import fitz
from PIL import Image, ImageDraw, ImageFilter

from learnova.parsers.pdf_images import extract_flat, is_blank


def _pdf_with(rgba: Image.Image):
    buf = io.BytesIO()
    rgba.save(buf, format="PNG")
    doc = fitz.open()
    page = doc.new_page(width=720, height=405)
    page.insert_image(fitz.Rect(100, 100, 500, 300), stream=buf.getvalue())
    xref = page.get_images(full=True)[0][0]
    return doc, xref


def test_drop_shadow_is_skipped():
    mask = Image.new("L", (400, 200), 0)
    ImageDraw.Draw(mask).rounded_rectangle((10, 10, 390, 190), 20, fill=255)
    shadow = Image.new("RGBA", (400, 200), (0, 0, 0, 0))
    shadow.putalpha(mask.filter(ImageFilter.GaussianBlur(6)))
    doc, xref = _pdf_with(shadow)
    assert doc.extract_image(xref).get("smask")            # the case LibreOffice produces
    assert extract_flat(doc, xref) is None


def test_masked_line_art_is_flattened_not_black():
    mask = Image.new("L", (400, 200), 0)
    d = ImageDraw.Draw(mask)
    for x in range(20, 380, 40):
        d.line((x, 20, x + 30, 180), fill=255, width=3)
    art = Image.new("RGBA", (400, 200), (0, 0, 0, 0))
    art.putalpha(mask)
    doc, xref = _pdf_with(art)
    raw = doc.extract_image(xref)["image"]
    assert is_blank(raw)                                    # raw samples alone: a black rectangle
    img = extract_flat(doc, xref)
    assert img is not None and img["ext"] == "png"
    assert not is_blank(img["image"])                       # black lines on white
    assert Image.open(io.BytesIO(img["image"])).convert("L").getpixel((5, 5)) > 240


def test_flat_opaque_panel_is_skipped():
    doc, xref = _pdf_with(Image.new("RGBA", (60, 40), (200, 30, 30, 255)))
    assert extract_flat(doc, xref) is None or not doc.extract_image(xref).get("smask")


def test_photo_without_mask_unchanged():
    photo = Image.linear_gradient("L").resize((120, 80)).convert("RGB")
    buf = io.BytesIO()
    photo.save(buf, format="JPEG")
    doc = fitz.open()
    page = doc.new_page()
    page.insert_image(fitz.Rect(10, 10, 130, 90), stream=buf.getvalue())
    xref = page.get_images(full=True)[0][0]
    assert extract_flat(doc, xref)["image"] == doc.extract_image(xref)["image"]
