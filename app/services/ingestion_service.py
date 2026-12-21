import os
from pathlib import Path

import pymupdf

from app.core.config import settings
from docx import Document as DocxDocument
from docx.table import Table
from docx.text.paragraph import Paragraph
from docx.oxml.table import CT_Tbl
from docx.oxml.text.paragraph import CT_P

def extract_text(storage_path: str, content_type: str) -> str:
    file_path = Path(storage_path)

    if not file_path.exists():
        raise FileNotFoundError(f"Document not found: {storage_path}")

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

    raise ValueError(f"Unsupported content type: {content_type}")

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
