"""Embedded PDF images with their transparency applied.

``doc.extract_image`` returns the raw colour samples and ignores the soft mask (``/SMask``). PDFs exported by
LibreOffice store many pictures as black (or grey) samples whose visible shape lives only in the mask, so the raw
bytes are a solid black rectangle. ``extract_flat`` applies the mask and flattens the picture onto white, which is
how it looks on the slide.

LibreOffice also exports every drop shadow as such an image: one flat colour plus a blurred mask. Those carry no
content, so ``extract_flat`` returns ``None`` for them and callers skip them.
"""
from __future__ import annotations

import io
from typing import Any, Dict, List, Optional

_MODES = {1: "L", 2: "LA", 3: "RGB", 4: "RGBA"}


def _flatten(doc, xref: int, smask: int) -> Optional[bytes]:
    import fitz
    from PIL import Image

    base = fitz.Pixmap(doc, xref)
    if base.alpha:
        base = fitz.Pixmap(base, 0)
    if base.colorspace and base.colorspace.n not in (1, 3):          # CMYK, Lab, … → RGB
        base = fitz.Pixmap(fitz.csRGB, base)
    mask = fitz.Pixmap(doc, smask)
    if (mask.width, mask.height) != (base.width, base.height):        # mask stored at another resolution
        m = Image.frombytes(_MODES[mask.n], (mask.width, mask.height), mask.samples).convert("L")
        m = m.resize((base.width, base.height))
        b = Image.frombytes(_MODES[base.n], (base.width, base.height), base.samples).convert("RGB")
        im = b.convert("RGBA")
        im.putalpha(m)
    else:
        both = fitz.Pixmap(base, mask)
        im = Image.frombytes(_MODES[both.n], (both.width, both.height), both.samples).convert("RGBA")
    flat = Image.new("RGB", im.size, "white")
    flat.paste(im, mask=im.split()[-1])
    out = io.BytesIO()
    flat.save(out, format="PNG")
    return out.getvalue()


def _solid_mask(doc, smask: int, opaque: float = 0.55) -> bool:
    """The mask is one filled blob (a shadow or a plain panel), not line art: most of it is opaque."""
    try:
        import fitz

        m = fitz.Pixmap(doc, smask)
        a = m.samples[m.n - 1::m.n] if m.n > 1 else m.samples
        step = max(1, len(a) // 20000)
        sample = a[::step]
        return sum(1 for v in sample if v >= 128) >= opaque * len(sample)
    except Exception:
        return False


def placed_images(page) -> List[Dict[str, Any]]:
    """Where each embedded image is drawn: [{"xref", "bbox"}]. Same answer as ``page.get_image_info(xrefs=True)`` for
    our purposes, but that call hashes every image's pixels to match them to their xrefs (30 of 39 s on a 63-slide
    deck); ``get_image_bbox`` finds the placement from the page's own drawing commands instead."""
    out: List[Dict[str, Any]] = []
    for item in page.get_images(full=True):
        try:
            r = page.get_image_bbox(item)
        except Exception:
            continue
        if r.is_empty or r.is_infinite:
            continue
        out.append({"xref": item[0], "bbox": (r.x0, r.y0, r.x1, r.y1)})
    return out


def extract_flat(doc, xref: int) -> Optional[Dict[str, Any]]:
    """``doc.extract_image(xref)`` with the soft mask applied (PNG on white); unchanged when there is no mask;
    ``None`` for a drop shadow or plain fill (one colour whose shape is only in the mask)."""
    img = doc.extract_image(xref)
    if not img or not img.get("smask"):
        return img
    if is_blank(img.get("image") or b"", spread=3) and _solid_mask(doc, img["smask"]):   # flat colour, blob mask: shadow
        return None
    try:
        png = _flatten(doc, xref, img["smask"])
    except Exception:
        png = None
    if not png:
        return img
    return dict(img, image=png, ext="png", smask=0)


def is_blank(data: bytes, spread: int = 10) -> bool:
    """True for a picture with (almost) no contrast: an all-black or all-white rectangle shows nothing."""
    try:
        from PIL import Image

        with Image.open(io.BytesIO(data)) as im:
            im.load()
            g = im.convert("L")
            g.thumbnail((96, 96))
            lo, hi = g.getextrema()
            return hi - lo < spread
    except Exception:
        return False
