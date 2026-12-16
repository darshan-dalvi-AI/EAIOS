"""Multi-format document parsing → list of text blocks with section/page metadata.
Layout-aware upgrades (unstructured / Docling / PaddleOCR) plug in behind the same interface."""
import csv
import os

Block = dict  # {"section": str, "page": int, "text": str}


def parse_file(path: str, doc_type: str) -> list[Block]:
    parser = {
        "pdf": _parse_pdf,
        "docx": _parse_docx,
        "pptx": _parse_pptx,
        "xlsx": _parse_xlsx,
        "csv": _parse_csv,
        "txt": _parse_txt,
        "image": _parse_image,
    }.get(doc_type)
    if parser is None:
        raise ValueError(f"No parser for doc_type={doc_type}")
    blocks = [b for b in parser(path) if b["text"].strip()]
    if not blocks:
        blocks = [{"section": "", "page": 0, "text": f"[No extractable text in {os.path.basename(path)}]"}]
    return blocks


def _parse_pdf(path: str) -> list[Block]:
    from pypdf import PdfReader

    reader = PdfReader(path)
    return [
        {"section": "", "page": i + 1, "text": (page.extract_text() or "")}
        for i, page in enumerate(reader.pages)
    ]


def _docx_style_name(para) -> str:
    """A paragraph's style name, or "" when Word can't resolve one.

    Files from Google Docs, LibreOffice and document generators often leave a
    paragraph pointing at no style, or at a style the file never defines.
    python-docx then returns None, and reading `.name` on it used to crash the
    parser and fail the whole upload.
    """
    try:
        style = para.style
    except Exception:  # noqa: BLE001 — a broken style reference is not fatal
        return ""
    return (getattr(style, "name", "") or "") if style is not None else ""


def _parse_docx(path: str) -> list[Block]:
    """Paragraphs AND tables, in the order they appear.

    Policies keep their key facts in tables (leave days, shift times, rates).
    Reading paragraphs only dropped every table, so "how many days of earned
    leave do we get?" could not be answered from a handbook that plainly says.
    Each table row becomes one line, cells joined by " | ", under the heading
    it sits beneath.
    """
    import docx
    from docx.table import Table
    from docx.text.paragraph import Paragraph

    document = docx.Document(path)
    blocks: list[Block] = []
    section = ""
    buffer: list[str] = []

    def flush() -> None:
        if buffer:
            blocks.append({"section": section, "page": 0, "text": "\n".join(buffer)})
            buffer.clear()

    for child in document.element.body.iterchildren():
        tag = child.tag.rsplit("}", 1)[-1]
        if tag == "p":
            para = Paragraph(child, document)
            text = para.text.strip()
            if not text:
                continue
            style = _docx_style_name(para)
            if style.startswith("Heading") or style == "Title":
                flush()
                section = text
            else:
                buffer.append(text)
        elif tag == "tbl":
            for row in Table(child, document).rows:
                cells: list[str] = []
                for cell in row.cells:
                    value = " ".join(cell.text.split())
                    if value and (not cells or cells[-1] != value):   # merged cells repeat
                        cells.append(value)
                if cells:
                    buffer.append(" | ".join(cells))
    flush()
    return blocks


def _parse_pptx(path: str) -> list[Block]:
    from pptx import Presentation

    blocks: list[Block] = []
    for i, slide in enumerate(Presentation(path).slides, start=1):
        texts = [
            shape.text_frame.text.strip()
            for shape in slide.shapes
            if shape.has_text_frame and shape.text_frame.text.strip()
        ]
        if texts:
            blocks.append({"section": texts[0][:80], "page": i, "text": "\n".join(texts)})
    return blocks


def _parse_xlsx(path: str, max_rows: int = 200) -> list[Block]:
    from openpyxl import load_workbook

    wb = load_workbook(path, read_only=True, data_only=True)
    blocks: list[Block] = []
    for sheet in wb.worksheets:
        lines: list[str] = []
        for r, row in enumerate(sheet.iter_rows(values_only=True)):
            if r >= max_rows:
                lines.append(f"... ({sheet.max_row - max_rows} more rows)")
                break
            cells = [str(c) for c in row if c is not None]
            if cells:
                lines.append(" | ".join(cells))
        if lines:
            blocks.append({"section": sheet.title, "page": 0, "text": "\n".join(lines)})
    return blocks


def _parse_csv(path: str, max_rows: int = 300) -> list[Block]:
    lines: list[str] = []
    with open(path, newline="", encoding="utf-8", errors="replace") as f:
        for r, row in enumerate(csv.reader(f)):
            if r >= max_rows:
                lines.append("... (truncated)")
                break
            lines.append(" | ".join(row))
    return [{"section": os.path.basename(path), "page": 0, "text": "\n".join(lines)}]


def _parse_txt(path: str) -> list[Block]:
    with open(path, encoding="utf-8", errors="replace") as f:
        content = f.read()
    blocks: list[Block] = []
    section = ""
    buffer: list[str] = []
    for line in content.splitlines():
        if line.startswith("#"):  # markdown heading → section boundary
            if buffer:
                blocks.append({"section": section, "page": 0, "text": "\n".join(buffer)})
                buffer = []
            section = line.lstrip("# ").strip()
        else:
            buffer.append(line)
    if buffer:
        blocks.append({"section": section, "page": 0, "text": "\n".join(buffer)})
    return blocks


def _ocr_image(path: str) -> str:
    """Read the text in a photo or scan. Empty string when OCR is unavailable.

    Built for phone photos ("Scan a page" in the phone app): they arrive
    rotated by EXIF rather than by pixels, at 12+ megapixels, in colour. Each
    of those makes OCR slower or wrong on a small server, so the image is
    turned upright, reduced to about 2,200 px on its long side (plenty for
    printed text) and converted to greyscale first. Any failure — no
    tesseract binary, an unreadable file, a timeout — leaves the upload
    indexed without OCR text rather than failing the whole document.
    """
    try:
        import pytesseract
        from PIL import Image, ImageOps
    except ImportError:
        return ""
    try:
        with Image.open(path) as raw:
            img = ImageOps.exif_transpose(raw)
            img = img.convert("L")
            longest = max(img.size)
            if longest > 2200:
                scale = 2200 / longest
                img = img.resize((max(1, int(img.width * scale)), max(1, int(img.height * scale))))
            return pytesseract.image_to_string(img, timeout=90).strip()
    except Exception:  # noqa: BLE001 — OCR is best-effort; the upload must still succeed
        import logging
        logging.getLogger(__name__).warning("OCR failed for %s", os.path.basename(path), exc_info=True)
        return ""


def _parse_image(path: str) -> list[Block]:
    """Vision pipeline: OCR (pytesseract) + VLM caption (local Ollama vision model), whichever is available."""
    blocks: list[Block] = []
    text = _ocr_image(path)
    if text:
        blocks.append({"section": "OCR", "page": 0, "text": text})

    from app.llm.provider import caption_image

    caption = caption_image(path)
    if caption:
        blocks.append({"section": "AI Caption", "page": 0, "text": caption})

    if not blocks:
        blocks.append({
            "section": "",
            "page": 0,
            "text": f"[Image '{os.path.basename(path)}' uploaded — install pytesseract for OCR or pull a vision model (e.g. `ollama pull llava`) for AI captioning]",
        })
    return blocks
