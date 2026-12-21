import pytest
import pymupdf

from docx import Document as DocxDocument

from app.services.ingestion_service import extract_text


PDF_TYPE = "application/pdf"
TXT_TYPE = "text/plain"
DOCX_TYPE = (
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
)


def test_extracts_text_from_txt(tmp_path):
    file_path = tmp_path / "sample.txt"
    file_path.write_text("Hello ScaleDocs", encoding="utf-8")

    result = extract_text(str(file_path), TXT_TYPE)

    assert result == "Hello ScaleDocs"


def test_extracts_pdf_text_with_page_markers(tmp_path):
    file_path = tmp_path / "sample.pdf"

    with pymupdf.open() as pdf:
        page_one = pdf.new_page()
        page_one.insert_text((72, 72), "First page content")

        page_two = pdf.new_page()
        page_two.insert_text((72, 72), "Second page content")

        pdf.save(file_path)

    result = extract_text(str(file_path), PDF_TYPE)

    assert "[Page 1]" in result
    assert "[Page 2]" in result
    assert "First page content" in result
    assert "Second page content" in result
    assert result.index("[Page 1]") < result.index("[Page 2]")


def test_extracts_docx_paragraphs_and_tables_in_order(tmp_path):
    file_path = tmp_path / "sample.docx"

    document = DocxDocument()
    document.add_paragraph("Introduction")

    table = document.add_table(rows=2, cols=2)
    table.cell(0, 0).text = "Name"
    table.cell(0, 1).text = "Role"
    table.cell(1, 0).text = "Abhinav"
    table.cell(1, 1).text = "Engineer"

    document.add_paragraph("Conclusion")
    document.save(file_path)

    result = extract_text(str(file_path), DOCX_TYPE)

    assert "Introduction" in result
    assert "Name | Role" in result
    assert "Abhinav | Engineer" in result
    assert "Conclusion" in result

    assert result.index("Introduction") < result.index("Name | Role")
    assert result.index("Abhinav | Engineer") < result.index("Conclusion")


def test_missing_file_raises_error(tmp_path):
    file_path = tmp_path / "missing.txt"

    with pytest.raises(FileNotFoundError):
        extract_text(str(file_path), TXT_TYPE)


def test_unsupported_content_type_raises_error(tmp_path):
    file_path = tmp_path / "sample.bin"
    file_path.write_bytes(b"sample")

    with pytest.raises(ValueError, match="Unsupported content type"):
        extract_text(str(file_path), "application/octet-stream")

def test_scanned_pdf_uses_ocr_fallback(tmp_path, monkeypatch):
    file_path = tmp_path / "scanned.pdf"

    with pymupdf.open() as pdf:
        page = pdf.new_page()
        page.insert_text((72, 72), "x")
        pdf.save(file_path)

    calls = []

    class FakeTextPage:
        pass

    def fake_ocr(self, **kwargs):
        calls.append(kwargs)
        return FakeTextPage()

    def fake_get_text(self, option="text", textpage=None, **kwargs):
        if textpage is not None:
            return "Recognized scanned document content"
        return "x"

    monkeypatch.setattr(
        pymupdf.Page,
        "get_textpage_ocr",
        fake_ocr
    )

    monkeypatch.setattr(
        pymupdf.Page,
        "get_text",
        fake_get_text
    )

    result = extract_text(str(file_path), PDF_TYPE)

    assert "Recognized scanned document content" in result
    assert "[Page 1]" in result
    assert calls == [
        {"language": "eng", "dpi": 150, "full": True}
    ]


def test_text_pdf_skips_ocr(tmp_path, monkeypatch):
    file_path = tmp_path / "normal.pdf"

    with pymupdf.open() as pdf:
        page = pdf.new_page()
        page.insert_text(
            (72, 72),
            "This is a normal PDF page containing enough readable text."
        )
        pdf.save(file_path)

    def fail_if_called(self, **kwargs):
        raise AssertionError("OCR should not run for text-based pages")

    monkeypatch.setattr(
        pymupdf.Page,
        "get_textpage_ocr",
        fail_if_called
    )

    result = extract_text(str(file_path), PDF_TYPE)

    assert "normal PDF page" in result

def test_mixed_pdf_uses_partial_ocr(tmp_path, monkeypatch):
    file_path = tmp_path / "mixed.pdf"

    with pymupdf.open() as pdf:
        page = pdf.new_page()
        page.insert_text(
            (72, 72),
            "This page contains enough native text to skip full-page OCR."
        )
        pdf.save(file_path)

    calls = []

    class FakeTextPage:
        pass

    def fake_get_image_info(self, **kwargs):
        return [{"bbox": (100, 100, 300, 300)}]

    def fake_ocr(self, **kwargs):
        calls.append(kwargs)
        return FakeTextPage()

    def fake_get_text(self, option="text", textpage=None, **kwargs):
        if textpage is not None:
            return (
                "This page contains enough native text to skip full-page OCR."
                "\nOCR recognized image content."
            )

        return (
            "This page contains enough native text to skip full-page OCR."
        )

    monkeypatch.setattr(
        pymupdf.Page,
        "get_image_info",
        fake_get_image_info
    )

    monkeypatch.setattr(
        pymupdf.Page,
        "get_textpage_ocr",
        fake_ocr
    )

    monkeypatch.setattr(
        pymupdf.Page,
        "get_text",
        fake_get_text
    )

    result = extract_text(str(file_path), PDF_TYPE)

    assert "OCR recognized image content." in result
    assert "[Page 1]" in result
    assert calls == [
        {"language": "eng", "dpi": 150, "full": False}
    ]