from pathlib import Path
from pypdf import PdfReader
from docx import Document as DocxDocument

def extract_text(storage_path: str, content_type: str) -> str:
    file_path = Path(storage_path)

    if not file_path.exists():
        raise FileNotFoundError(f"Document not found: {storage_path}")

    if content_type == "text/plain":
        return file_path.read_text(encoding="utf-8")

    if content_type == "application/pdf":
        reader = PdfReader(str(file_path))

        text = []

        for page in reader.pages:
            text.append(page.extract_text() or "")


        return "\n".join(text)

    if content_type == "application/vnd.openxmlformats-officedocument.wordprocessingml.document":
        document = DocxDocument(str(file_path))

        return "\n".join(
            paragraph.text for paragraph in document.paragraphs
        )


    raise ValueError(f"Unsopported content type: {content_type}")