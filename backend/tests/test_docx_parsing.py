"""Word files from any tool must index, tables included.

Two faults found while loading a realistic company handbook:
- A paragraph with no resolvable style (normal in files from Google Docs,
  LibreOffice and document generators) crashed the parser, so the whole
  upload showed "failed".
- Tables were skipped entirely, so facts that live in a table (leave days,
  shift times, prices) could never be found or cited.
"""
import io
import zipfile

from app.rag import parsers

W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"


def _p(text, style=None):
    ppr = f'<w:pPr><w:pStyle w:val="{style}"/></w:pPr>' if style else ""
    return f"<w:p>{ppr}<w:r><w:t>{text}</w:t></w:r></w:p>"


def _tbl(rows):
    trs = "".join("<w:tr>" + "".join(f"<w:tc><w:p><w:r><w:t>{c}</w:t></w:r></w:p></w:tc>" for c in r) + "</w:tr>"
                  for r in rows)
    return f"<w:tbl>{trs}</w:tbl>"


def _docx(tmp_path, body: str, with_styles: bool) -> str:
    """A minimal .docx written by hand — no styles part unless asked for."""
    ct = ('<?xml version="1.0" encoding="UTF-8"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
          '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
          '<Default Extension="xml" ContentType="application/xml"/>'
          '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
          + ('<Override PartName="/word/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"/>' if with_styles else "")
          + "</Types>")
    rels = ('<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>'
            "</Relationships>")
    doc_rels = ('<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                + ('<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>' if with_styles else "")
                + "</Relationships>")
    styles = (f'<?xml version="1.0" encoding="UTF-8"?><w:styles xmlns:w="{W}">'
              '<w:style w:type="paragraph" w:styleId="Heading1"><w:name w:val="heading 1"/></w:style></w:styles>')
    document = f'<?xml version="1.0" encoding="UTF-8"?><w:document xmlns:w="{W}"><w:body>{body}</w:body></w:document>'
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("[Content_Types].xml", ct)
        z.writestr("_rels/.rels", rels)
        z.writestr("word/_rels/document.xml.rels", doc_rels)
        z.writestr("word/document.xml", document)
        if with_styles:
            z.writestr("word/styles.xml", styles)
    path = tmp_path / "policy.docx"
    path.write_bytes(buf.getvalue())
    return str(path)


def test_paragraphs_without_a_style_do_not_fail_the_upload(tmp_path):
    # The styles part defines headings but no default paragraph style, as
    # generated files often do: an unstyled paragraph then resolves to None.
    path = _docx(tmp_path, _p("Leave policy") + _p("Apply three working days in advance."), with_styles=True)
    blocks = parsers.parse_file(path, "docx")
    assert "Apply three working days in advance." in " ".join(b["text"] for b in blocks)


def test_tables_are_read_in_place_under_their_heading(tmp_path):
    body = (_p("3. Leave", "Heading1") + _p("Leave per year:")
            + _tbl([["Leave type", "Days"], ["Earned leave", "21"], ["Casual leave", "7"]])
            + _p("4. Safety", "Heading1") + _p("Wear safety shoes."))
    blocks = parsers.parse_file(_docx(tmp_path, body, with_styles=True), "docx")
    leave = next(b for b in blocks if b["section"] == "3. Leave")
    assert "Earned leave | 21" in leave["text"]
    assert leave["text"].index("Leave per year:") < leave["text"].index("Earned leave | 21")
    safety = next(b for b in blocks if b["section"] == "4. Safety")
    assert "Earned leave" not in safety["text"]
