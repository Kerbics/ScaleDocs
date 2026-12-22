import pytest
import pymupdf

from docx import Document as DocxDocument
from openpyxl import Workbook

from app.services.ingestion_service import extract_text, extract_pdf_layout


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

def test_extract_pdf_layout_preserves_page_and_block_metadata(tmp_path):
    file_path = tmp_path / "layout.pdf"

    with pymupdf.open() as pdf:
        page = pdf.new_page(width=595, height=842)

        page.insert_text(
            (72, 72),
            "Introduction"
        )

        page.insert_text(
            (72, 120),
            "This document contains structured text."
        )

        pdf.save(file_path)

    result = extract_pdf_layout(str(file_path))

    assert len(result.pages) == 1

    page = result.pages[0]

    assert page.page_number == 1
    assert page.width == 595
    assert page.height == 842

    assert len(page.blocks) >= 2
    assert all(block.bbox for block in page.blocks)
    assert "Introduction" in result.to_text()
    assert "structured text" in result.to_text()

def test_extract_pdf_layout_preserves_columns_and_table(tmp_path):
    file_path = tmp_path / "columns_and_table.pdf"

    with pymupdf.open() as pdf:
        page = pdf.new_page(width=612, height=792)

        page.insert_text((50, 50), "DOCUMENT LAYOUT TEST", fontsize=18)

        page.insert_text((50, 100), "LEFT COLUMN", fontsize=13)
        page.insert_text((50, 125), "Left paragraph one.", fontsize=11)
        page.insert_text((50, 145), "Left paragraph two.", fontsize=11)

        page.insert_text((330, 100), "RIGHT COLUMN", fontsize=13)
        page.insert_text((330, 125), "Right paragraph one.", fontsize=11)
        page.insert_text((330, 145), "Right paragraph two.", fontsize=11)

        rows = [
            ["Name", "Department", "Experience"],
            ["Abhinav", "Engineering", "1 year"],
            ["Alex", "Research", "2 years"],
        ]

        x0, y0 = 50, 220
        col_widths = [150, 180, 150]
        row_height = 35

        for row_index, row in enumerate(rows):
            y = y0 + row_index * row_height
            x = x0

            for col_index, value in enumerate(row):
                width = col_widths[col_index]

                page.draw_rect(
                    pymupdf.Rect(x, y, x + width, y + row_height),
                    width=0.8
                )

                page.insert_text(
                    (x + 8, y + 22),
                    value,
                    fontsize=10
                )

                x += width

        page.insert_text(
            (50, 370),
            "This paragraph appears below the table.",
            fontsize=11
        )

        pdf.save(file_path)

    result = extract_pdf_layout(str(file_path))

    blocks = result.pages[0].blocks
    block_texts = [block.text for block in blocks]

    assert block_texts.index("LEFT COLUMN") < block_texts.index(
        "Left paragraph one."
    )
    assert block_texts.index("Left paragraph one.") < block_texts.index(
        "Left paragraph two."
    )
    assert block_texts.index("Left paragraph two.") < block_texts.index(
        "RIGHT COLUMN"
    )
    assert block_texts.index("RIGHT COLUMN") < block_texts.index(
        "Right paragraph one."
    )

    table_blocks = [
        block for block in blocks
        if block.block_type == "table"
    ]

    assert len(table_blocks) == 1

    assert table_blocks[0].table_rows == [
        ["Name", "Department", "Experience"],
        ["Abhinav", "Engineering", "1 year"],
        ["Alex", "Research", "2 years"],
    ]

    assert block_texts.index(table_blocks[0].text) < block_texts.index(
        "This paragraph appears below the table."
    )

def test_extract_xlsx_preserves_sheet_names_and_rows(tmp_path):
    file_path = tmp_path / "sample.xlsx"

    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Employees"

    sheet.append(["Name", "Department"])
    sheet.append(["Abhinav", "Engineering"])
    sheet.append(["Rahul", "Finance"])

    second_sheet = workbook.create_sheet("Summary")
    second_sheet.append(["Total Employees", 2])

    workbook.save(file_path)
    workbook.close()

    result = extract_text(
        str(file_path),
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )

    assert "[Sheet: Employees]" in result
    assert "Name | Department" in result
    assert "Abhinav | Engineering" in result
    assert "[Sheet: Summary]" in result
    assert "Total Employees | 2" in result


def test_extract_html_preserves_headings_paragraphs_and_tables(tmp_path):
    file_path = tmp_path / "sample.html"

    file_path.write_text(
        """
        <html>
            <body>
                <h1>Employee Report</h1>
                <p>Quarterly performance report.</p>
                <table>
                    <tr><th>Name</th><th>Score</th></tr>
                    <tr><td>Abhinav</td><td>95</td></tr>
                </table>
                <script>ignore_this_script()</script>
                <style>.hidden { display: none; }</style>
            </body>
        </html>
        """,
        encoding="utf-8"
    )

    result = extract_text(str(file_path), "text/html")

    assert "Employee Report" in result
    assert "Quarterly performance report." in result
    assert "Name | Score" in result
    assert "Abhinav | 95" in result
    assert "ignore_this_script" not in result
    assert ".hidden" not in result


def test_extract_html_accepts_xhtml_mime_type(tmp_path):
    file_path = tmp_path / "sample.html"
    file_path.write_text(
        "<html><body><h1>XHTML Report</h1></body></html>",
        encoding="utf-8"
    )

    result = extract_text(str(file_path), "application/xhtml+xml")

    assert "XHTML Report" in result


def test_extract_xls_preserves_sheet_names_and_rows(tmp_path, monkeypatch):
    from types import SimpleNamespace
    import app.services.ingestion_service as ingestion_service

    file_path = tmp_path / "sample.xls"
    file_path.write_bytes(b"mock xls content")

    data = [
        ["Name", "Department"],
        ["Abhinav", "Engineering"]
    ]

    fake_sheet = SimpleNamespace(
        name="Employees",
        nrows=2,
        ncols=2,
        cell=lambda row, col: SimpleNamespace(
            ctype=1,
            value=data[row][col]
        )
    )

    class FakeWorkbook:
        def sheets(self):
            return [fake_sheet]

        def release_resources(self):
            pass

    monkeypatch.setattr(
        ingestion_service.xlrd,
        "open_workbook",
        lambda *args, **kwargs: FakeWorkbook()
    )

    result = extract_text(
        str(file_path),
        "application/vnd.ms-excel"
    )

    assert "[Sheet: Employees]" in result
    assert "Name | Department" in result
    assert "Abhinav | Engineering" in result


def test_extract_text_normalizes_content_type_parameters(tmp_path):
    file_path = tmp_path / "sample.txt"
    file_path.write_text("Hello ScaleDocs", encoding="utf-8")

    result = extract_text(
        str(file_path),
        "text/plain; charset=utf-8"
    )

    assert result == "Hello ScaleDocs"