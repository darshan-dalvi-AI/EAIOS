"""Photos and scans must become searchable text.

"Scan a page" in the phone app uploads a camera photo. The live server had no
OCR engine installed, so every photo was indexed as a placeholder sentence and
nothing on the page could be found or cited. And had the engine been missing
while its Python wrapper was present, the old code raised instead of skipping,
failing the whole upload.

These pin the behaviour: a large, sideways phone photo is read correctly, and
an OCR failure never takes the upload down with it.
"""
import io
import shutil

import pytest
from PIL import Image, ImageDraw, ImageFont

from app.rag import parsers

needs_tesseract = pytest.mark.skipif(
    shutil.which("tesseract") is None, reason="tesseract binary not installed")

LINES = ["GOODS RECEIPT NOTE GRN-2611-044", "Supplier Deccan Steel Traders",
         "Heat number H-77218 EN19 billets", "Accepted 4800 kg Rejected 0 kg"]


def _font(size):
    for name in ("DejaVuSans.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default()


def _photo(tmp_path, *, sideways: bool, big: bool):
    w, h = (4000, 3000) if big else (1600, 1000)
    img = Image.new("RGB", (w, h), (236, 232, 222))
    draw = ImageDraw.Draw(img)
    font = _font(int(h / 20))
    for i, line in enumerate(LINES):
        draw.text((int(w * 0.06), int(h * (0.12 + i * 0.18))), line, fill=(25, 25, 30), font=font)
    path = tmp_path / "scan.jpg"
    if sideways:
        # A phone stores the pixels sideways and says "rotate me" in EXIF.
        rotated = img.rotate(90, expand=True)
        exif = Image.Exif()
        exif[0x0112] = 6   # Orientation: rotate 90° CW to display
        rotated.save(path, "JPEG", quality=90, exif=exif.tobytes())
    else:
        img.save(path, "JPEG", quality=90)
    return str(path)


@needs_tesseract
def test_a_large_sideways_phone_photo_is_read(tmp_path):
    text = parsers._ocr_image(_photo(tmp_path, sideways=True, big=True))
    assert "GRN-2611-044" in text.replace(" ", "")
    assert "Deccan" in text and "H-77218" in text


@needs_tesseract
def test_an_image_upload_is_indexed_as_its_text(tmp_path):
    blocks = parsers.parse_file(_photo(tmp_path, sideways=False, big=False), "image")
    joined = " ".join(b["text"] for b in blocks)
    assert "Deccan Steel Traders" in joined
    assert "install pytesseract" not in joined


def test_ocr_failure_never_fails_the_upload(tmp_path, monkeypatch):
    pytesseract = pytest.importorskip("pytesseract")

    def broken(*_a, **_k):
        raise pytesseract.TesseractNotFoundError()

    monkeypatch.setattr(pytesseract, "image_to_string", broken)
    path = _photo(tmp_path, sideways=False, big=False)
    assert parsers._ocr_image(path) == ""
    blocks = parsers.parse_file(path, "image")
    assert blocks and blocks[0]["text"]          # still indexed, with the placeholder


def test_a_corrupt_image_is_skipped_not_raised(tmp_path):
    bad = tmp_path / "broken.png"
    bad.write_bytes(b"\x89PNG\r\n\x1a\nnot really an image")
    assert parsers._ocr_image(str(bad)) == ""
    assert parsers.parse_file(str(bad), "image")
