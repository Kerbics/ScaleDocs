import os
from pathlib import Path

import pymupdf
import xlrd
from openpyxl import load_workbook
from lxml import html

from app.core.config import settings
from docx import Document as DocxDocument
from docx.table import Table
from docx.text.paragraph import Paragraph
from docx.oxml.table import CT_Tbl
from docx.oxml.text.paragraph import CT_P

from dataclasses import dataclass, field

@dataclass
class ExtractedBlock:
    block_index: int
    block_type: str
    text: str
    bbox: tuple[float, float, float, float]
    table_rows: list[list[str]] = field(default_factory=list)

@dataclass
class ExtractedPage:
    page_number: int
    width: float
    height: float
    blocks: list[ExtractedBlock] = field(default_factory=list)

@dataclass
class ExtractedDocument:
    pages: list[ExtractedPage]

    def to_text(self) -> str:
        output = []

        for page in self.pages:
            page_text = [
                block.text
                for block in page.blocks
                if block.text.strip()
            ]

            if page_text:
                output.append(
                    f"[Page {page.page_number}]\n"
                    + "\n\n".join(page_text)
                )

        return "\n\n".join(output)

def extract_text(storage_path: str, content_type: str) -> str:
    file_path = Path(storage_path)

    if not file_path.exists():
        raise FileNotFoundError(f"Document not found: {storage_path}")

    content_type = (content_type or "").lower().split(";")[0].strip()

    if content_type == "text/plain":
        return file_path.read_text(encoding="utf-8")

    if content_type == "application/pdf":
        pages=[]

        with pymupdf.open(file_path) as pdf:
            for page in pdf:
                page_text = page.get_text(
                    "text",
                    sort=True
                    ).strip()

                has_images = bool(
                    page.get_image_info(xrefs=True)
                )

                if settings.OCR_ENABLED:
                    needs_full_ocr = (
                        len(page_text) < settings.OCR_MIN_TEXT_LENGTH
                    )

                    needs_partial_ocr = (
                        not needs_full_ocr
                        and has_images
                    )

                    if needs_full_ocr or needs_partial_ocr:
                        _configure_ocr()

                        text_page = page.get_textpage_ocr(
                            language=settings.OCR_LANGUAGE,
                            dpi=settings.OCR_DPI,
                            full=needs_full_ocr
                        )

                        page_text = page.get_text(
                            "text",
                            textpage=text_page,
                            sort=True
                        ).strip()

                if page_text:
                    pages.append(
                        f"[Page {page.number + 1}]\n{page_text}"
                    )

        return "\n\n".join(pages)

    if content_type == "application/vnd.openxmlformats-officedocument.wordprocessingml.document":
        document = DocxDocument(str(file_path))
        content =[]

        for block in document.element.body.iterchildren():
            if isinstance(block,CT_P):
                paragraph = Paragraph(block, document)

                if paragraph.text.strip():
                    content.append(paragraph.text.strip())

            elif isinstance(block, CT_Tbl):
                table = Table(block, document)

                for row in table.rows:
                    cells = [
                        cell.text.strip().replace("\n", " ")
                        for cell in row.cells
                    ]

                    if any(cells):
                        content.append(" | ".join(cells))

        return "\n\n".join(content)

    elif content_type == (
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    ):
        return _extract_xlsx_text(storage_path)

    elif content_type == "application/vnd.ms-excel":
        return _extract_xls_text(storage_path)

    elif content_type in {"text/html", "application/xhtml+xml"}:
        return _extract_html_text(storage_path)

    raise ValueError(f"Unsupported content type: {content_type}")

def _extract_xlsx_text(storage_path: str) -> str:
    workbook = load_workbook(
        storage_path,
        read_only=True,
        data_only=True
    )

    output = []

    try:
        for sheet in workbook.worksheets:
            rows = []

            for row in sheet.iter_rows(values_only=True):
                values = []

                for value in row:
                    if isinstance(value, float) and value.is_integer():
                        value = int(value)

                    values.append(
                        str(value).strip() if value is not None else ""
                    )

                if any(values):
                    rows.append(" | ".join(values))

            if rows:
                output.append(
                    f"[Sheet: {sheet.title}]\n" +
                    "\n".join(rows)
                )
    finally:
        workbook.close()

    return "\n\n".join(output)

def _extract_xls_text(storage_path: str) -> str:
    workbook = xlrd.open_workbook(
        storage_path,
        on_demand=True
    )

    output = []

    try:
        for sheet in workbook.sheets():
            rows = []

            for row_index in range(sheet.nrows):

                values = []

                for col_index in range(sheet.ncols):
                    cell = sheet.cell(row_index, col_index)
                    value = cell.value

                    if (
                        cell.ctype == xlrd.XL_CELL_NUMBER
                        and isinstance(value, float)
                        and value.is_integer()
                    ):
                        value = int(value)

                    values.append(str(value).strip() if value is not None and value != "" else "")

                if any(values):
                    rows.append(" | ".join(values))

            if rows:
                output.append(
                    f"[Sheet: {sheet.name}]\n" +
                    "\n".join(rows)
                )
    finally:
        workbook.release_resources()

    return "\n\n".join(output)

def _extract_html_text(storage_path: str) -> str:
    with open(storage_path, "r", encoding="utf-8", errors="replace") as file:
        content = file.read()

    if not content.strip():
        return ""

    try:
        document = html.fromstring(content)
    except Exception as exc:
        raise ValueError(
            f"Unable to parse HTML document: {exc}"
        ) from exc

    for element in document.xpath(
        "//script | //style | //noscript | //template"
    ):
        element.drop_tree()

    output = []

    for element in document.iter():
        tag = element.tag

        if not isinstance(tag, str):
            continue

        tag = tag.lower()

        if tag in {"h1", "h2", "h3", "h4", "h5", "h6", "p", "li"}:

            if tag == "li":
                text = " ".join(
                    part.strip()
                    for part in element.xpath(".//text()[not(ancestor::li[ancestor::li])]")
                    if part.strip()
                ).strip()
            else:
                text = " ".join(element.itertext()).strip()

            if text:
                output.append(text)

        elif tag == "tr":
            cells = element.xpath("./th | ./td")

            values = [
                " ".join(cell.itertext()).strip()
                for cell in cells
            ]

            if any(values):
                output.append(" | ".join(values))

    return "\n\n".join(output)



def extract_pdf_layout(storage_path: str) -> ExtractedDocument:
    file_path = Path(storage_path)

    if not file_path.exists():
        raise FileNotFoundError(
            f"Document not found: {storage_path}"
        )

    pages = []

    with pymupdf.open(file_path) as pdf:
        for page in pdf:
            native_text = page.get_text("text", sort=True).strip()

            has_images = bool(
                page.get_image_info(xrefs=True)
            )

            text_page = None

            if settings.OCR_ENABLED:
                needs_full_ocr = (
                    len(native_text) < settings.OCR_MIN_TEXT_LENGTH
                )

                needs_partial_ocr = (
                    not needs_full_ocr and has_images
                )

                if needs_full_ocr or needs_partial_ocr:
                    _configure_ocr()

                    text_page = page.get_textpage_ocr(
                        language=settings.OCR_LANGUAGE,
                        dpi=settings.OCR_DPI,
                        full=needs_full_ocr
                    )

            page_data = page.get_text(
                "dict",
                sort=True,
                textpage=text_page
            )

            extracted_page = ExtractedPage(
                page_number=page.number + 1,
                width=page.rect.width,
                height=page.rect.height
            )

            # Detect tables first so their text isn't duplicated
            # as ordinary text blocks.
            table_blocks = []
            table_bboxes = []

            try:
                detected_tables = page.find_tables()

                for table in detected_tables.tables:
                    rows = [
                        [
                            str(cell).strip() if cell is not None else ""
                            for cell in row
                        ]
                        for row in table.extract()
                    ]

                    rows = [
                        row for row in rows
                        if any(cell for cell in row)
                    ]

                    if not rows:
                        continue

                    bbox = tuple(float(v) for v in table.bbox)

                    table_bboxes.append(bbox)

                    table_text = "\n".join(
                        " | ".join(row)
                        for row in rows
                    )

                    table_blocks.append(
                        ExtractedBlock(
                            block_index=0,
                            block_type="table",
                            text=table_text,
                            bbox=bbox,
                            table_rows=rows
                        )
                    )

            except Exception:
                # Keep ordinary text extraction available if
                # table detection fails on an unusual PDF.
                pass

            # Extract ordinary text blocks.
            for block in page_data.get("blocks", []):
                if block.get("type") != 0:
                    continue

                bbox = tuple(
                    float(value)
                    for value in block["bbox"]
                )

                # Skip text already represented by a table.
                center_x = (bbox[0] + bbox[2]) / 2
                center_y = (bbox[1] + bbox[3]) / 2

                inside_table = any(
                    x0 <= center_x <= x1
                    and y0 <= center_y <= y1
                    for x0, y0, x1, y1 in table_bboxes
                )

                if inside_table:
                    continue

                lines = block.get("lines", [])

                block_text = "\n".join(
                    "".join(
                        span.get("text", "")
                        for span in line.get("spans", [])
                    )
                    for line in lines
                ).strip()

                if not block_text:
                    continue

                extracted_page.blocks.append(
                    ExtractedBlock(
                        block_index=0,
                        block_type="text",
                        text=block_text,
                        bbox=bbox
                    )
                )

            extracted_page.blocks.extend(table_blocks)

            # Correct the reading order after collecting all blocks.
            extracted_page.blocks = _order_pdf_blocks(
                extracted_page.blocks,
                extracted_page.width
            )

            # Reassign indexes after ordering.
            for index, block in enumerate(extracted_page.blocks):
                block.block_index = index

            pages.append(extracted_page)

    return ExtractedDocument(pages=pages)

def _order_pdf_blocks(
    blocks: list[ExtractedBlock],
    page_width: float
) -> list[ExtractedBlock]:

    sorted_blocks = sorted(
        blocks,
        key=lambda block: (block.bbox[1], block.bbox[0])
    )

    text_blocks = [
        block for block in sorted_blocks
        if block.block_type == "text"
    ]

    midpoint = page_width / 2

    left_blocks = [
        block for block in text_blocks
        if (block.bbox[0] + block.bbox[2]) / 2 < midpoint
    ]

    right_blocks = [
        block for block in text_blocks
        if (block.bbox[0] + block.bbox[2]) / 2 >= midpoint
    ]

    if len(left_blocks) < 2 or len(right_blocks) < 2:
        return sorted_blocks

    shared_top = max(
        min(block.bbox[1] for block in left_blocks),
        min(block.bbox[1] for block in right_blocks)
    )

    shared_bottom = min(
        max(block.bbox[3] for block in left_blocks),
        max(block.bbox[3] for block in right_blocks)
    )

    if shared_bottom <= shared_top:
        return sorted_blocks

    column_blocks = [
        block for block in text_blocks
        if block.bbox[1] <= shared_bottom
        and block.bbox[3] >= shared_top
    ]

    column_ids = {id(block) for block in column_blocks}

    # Keep full-width and non-column blocks in their original
    # vertical positions. Insert the two columns at the first
    # column block's position.
    column_left = sorted(
        [
            block for block in column_blocks
            if (block.bbox[0] + block.bbox[2]) / 2 < midpoint
        ],
        key=lambda block: block.bbox[1]
    )

    column_right = sorted(
        [
            block for block in column_blocks
            if (block.bbox[0] + block.bbox[2]) / 2 >= midpoint
        ],
        key=lambda block: block.bbox[1]
    )

    ordered = []
    inserted_columns = False

    for block in sorted_blocks:
        if id(block) in column_ids:
            if not inserted_columns:
                ordered.extend(column_left)
                ordered.extend(column_right)
                inserted_columns = True
            continue

        ordered.append(block)

    return ordered


def _configure_ocr() -> None:
    if not settings.OCR_ENABLED:
        raise RuntimeError("OCR is disabled")

    executable = settings.TESSERACT_CMD or "tesseract"

    if os.path.isabs(executable) and not Path(executable).is_file():
        raise RuntimeError(
            f"Tesseract executable not found: {executable}"
        )

    if settings.TESSDATA_PREFIX:
        tessdata_dir = Path(settings.TESSDATA_PREFIX)

        if not tessdata_dir.is_dir():
            raise RuntimeError(
                f"Tesseract data directory not found: {tessdata_dir}"
            )

        os.environ["TESSDATA_PREFIX"] = str(tessdata_dir)

    if settings.TESSERACT_CMD:
        executable_path = Path(settings.TESSERACT_CMD)

        if executable_path.is_absolute():
            os.environ["PATH"] = (
                str(executable_path.parent)
                + os.pathsep
                + os.environ.get("PATH", "")
            )
