import re
from dataclasses import dataclass


@dataclass
class ParentSection:
    parent_index: int
    title: str
    content: str

@dataclass
class ChildChunk:
    chunk_index: int
    parent_index: int
    content: str

def clean_text(text: str) -> str:
    
    # Normalize line brea
    text = text.replace("\r\n", "\n").replace("\r", "\n")

    # Remove excessive spaces
    text = re.sub(r"[ \t]+"," ", text)

    # Remove excessive blank lines
    text = re.sub(r"\n{3,}","\n\n", text)

    return text.strip()

def _is_heading(paragraph: str) -> bool:
    paragraph = paragraph.strip()

    if not paragraph or len(paragraph) > 80:
        return False

    # Markdown headings.
    if re.match(r"^#{1,6}\s+\S", paragraph):
        return True

    # Numbered headings.
    if re.match(r"^\d+(?:\.\d+)*[.)]?\s+\S", paragraph):
        return True

    # Reject bullets, metadata, dates, and contact information.
    if re.search(r"[\d@|,]", paragraph):
        return False

    if paragraph.startswith(("-", "•", "-", "*")):
        return False

    # Reject normal sentences.
    if paragraph.endswith((".", "!", "?", ";", ":")):
        return False

    # Generic title-case heading heuristic.
    words = re.findall(r"[A-Za-z][A-Za-z'-]*", paragraph)

    if not words:
        return False

    title_case_words = sum(
        word[0].isupper() or word.isupper()
        for word in words
    )

    return title_case_words / len(words) >= 0.8

def _build_parent_sections(
        text: str,
        parent_size: int
) -> list[ParentSection]:

    paragraphs = [
        line.strip()
        for line in text.splitlines()
        if line.strip()
    ]

    grouped_sections = []
    current_title = "Document"
    current_paragraphs = []

    def flush_section():
        if current_paragraphs:
            grouped_sections.append((
                current_title,
                current_paragraphs.copy()
            ))
            current_paragraphs.clear()


    for paragraph in paragraphs:
        # Treat the first line as the document title, not a section.
        if _is_heading(paragraph):
            flush_section()
            current_title = re.sub(
                r"^#{1,6}\s*", "", paragraph
            ).strip()

        current_paragraphs.append(paragraph)

    flush_section()

    parents = []

    for title, section_paragraphs in grouped_sections:
        current_parts = []
        current_length = 0

        for paragraph in section_paragraphs:
            paragraph_parts = (
                chunk_text(paragraph, parent_size, 0)
                if len(paragraph) > parent_size
                else [paragraph]
            )

            for part in paragraph_parts:
                additional_length = len(part) + (
                    2 if current_parts else 0
                )
                if (
                    current_parts
                    and current_length + additional_length > parent_size
                ):
                    parents.append(
                        ParentSection(
                            parent_index=len(parents),
                            title=title,
                            content="\n\n".join(current_parts)
                        )
                    )
                    current_parts = []
                    current_length = 0

                current_parts.append(part)
                current_length += len(part) + (
                    2 if len(current_parts) > 1 else 0
                )

        if current_parts:
            parents.append(
                ParentSection(
                    parent_index=len(parents),
                    title=title,
                    content="\n\n".join(current_parts)
                )
            )

    return parents

def build_hierarchical_chunks(
        text: str,
        parent_size: int = 2200,
        child_size: int = 850,
        child_overlap: int = 120
) -> tuple[list[ParentSection], list[ChildChunk]]:

    if parent_size <= 0 or child_size <= 0:
        raise ValueError("Chunk sizes must be positive")

    if child_size > parent_size:
        raise ValueError("Child size cannot exceed parent size")

    if child_overlap < 0 or child_overlap >= child_size:
        raise ValueError("Invalid child overlap")

    text = clean_text(text)

    if not text:
        return [], []

    parents = _build_parent_sections(text, parent_size)
    children = []

    for parent in parents:
        child_contents = chunk_text(
            parent.content,
            chunk_size=child_size,
            chunk_overlap=child_overlap
        )

        for content in child_contents:
            children.append(
                ChildChunk(
                    chunk_index=len(children),
                    parent_index=parent.parent_index,
                    content=content
                )
            )

    return parents, children

def chunk_text(
        text: str,
        chunk_size: int = 1000,
        chunk_overlap: int = 150
) -> list[str]:

    if chunk_size <= 0:
        raise ValueError("Chunk size must be positive")

    if chunk_overlap < 0 or chunk_overlap >= chunk_size:
        raise ValueError("Overlap must be non-negative and smaller than the chunk size")

    text = clean_text(text)

    if not text:
        return []

    chunks = []
    start = 0

    while start < len(text):
        end = min(start + chunk_size, len(text))

        # Avoid cutting words where possible
        if end < len(text):
            boundary = text.rfind(" ", start, end)

            if boundary > start + int(chunk_size * 0.7):
                end = boundary

        chunk = text[start:end].strip()

        if chunk:
            chunks.append(chunk)

        if end >= len(text):
            break

        start = max(end-chunk_overlap, start +1)

        while start < len(text) and text[start].isspace():
            start += 1

    return chunks



