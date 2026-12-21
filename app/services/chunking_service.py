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
    
    # Normalize line breaks.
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
        # Start a new section when a heading is detected.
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

def _pack_structured_units(
    units: list[str],
    max_size: int,
    overlap: int = 0,
) -> list[str]:
    """Pack structural units while retaining optional overlap."""
    packed = []
    current = []
    current_length = 0
    has_new_content = False

    def flush_with_overlap():
        nonlocal current, current_length, has_new_content

        if not current or not has_new_content:
            return

        packed.append("\n\n".join(current))

        overlap_units = []
        overlap_length = 0

        for unit in reversed(current):
            additional_length = len(unit) + (
                2 if overlap_units else 0
            )

            if overlap_length + additional_length > overlap:
                break

            overlap_units.insert(0, unit)
            overlap_length += additional_length

        current = overlap_units
        current_length = overlap_length
        has_new_content = False

    for unit in units:
        if not unit.strip():
            continue

        if len(unit) > max_size:
            if has_new_content:
                flush_with_overlap()

            # Do not emit carried overlap as a standalone chunk.
            current = []
            current_length = 0
            has_new_content = False

            packed.extend(
                chunk_text(
                    unit,
                    max_size,
                    min(overlap, max_size - 1),
                )
            )
            continue

        additional_length = len(unit) + (
            2 if current else 0
        )

        if current and current_length + additional_length > max_size:
            if has_new_content:
                flush_with_overlap()
            else:
                current = []
                current_length = 0

            additional_length = len(unit) + (
                2 if current else 0
            )

            if current and current_length + additional_length > max_size:
                current = []
                current_length = 0
                additional_length = len(unit)

        current.append(unit)
        current_length += additional_length
        has_new_content = True

    if current and has_new_content:
        packed.append("\n\n".join(current))

    return packed

def _format_table_units(
       rows: list[list[str]],
       max_size: int
) -> list[str]:
    """Keep table rows intact and repeat the header across table chunks."""
    normalized_rows = [
        [str(cell or "").strip() for cell in row]
        for row in rows
        if any(str(cell or "").strip() for cell in row)
    ]

    if not normalized_rows:
        return []

    formatted_rows = [
        " | ".join(row)
        for row in normalized_rows
    ]

    header = formatted_rows[0]
    data_rows = formatted_rows[1:]

    units = []
    current_rows = []

    for row in data_rows:
        candidate = [header, *current_rows, row]
        candidate_text = "\n".join(candidate)

        if current_rows and len(candidate_text) > max_size:
            units.append("\n".join([header, *current_rows]))
            current_rows = []

        if len(row) + len(header) + 1 > max_size:
            if current_rows:
                units.append("\n".join([header, *current_rows]))
                current_rows = []

            units.extend(chunk_text(row, max_size, 0))
        else:
            current_rows.append(row)

    if current_rows:
        units.append("\n".join([header, *current_rows]))

    if not data_rows:
        units.append(header)

    return units

def build_structured_hierarchical_chunks(
        document,
        parent_size: int = 2200,
        child_size: int = 850,
        child_overlap: int = 120
) -> tuple[list[ParentSection], list[ChildChunk]]:
    """
    Build hierarchical chunks directly from an ExtractedDocument.

    Preserves page markers, section headings and table row boundaries.
    """
    if parent_size <= 0 or child_size <= 0:
        raise ValueError("Chunk sizes must be positive")

    if child_size > parent_size:
        raise ValueError("Child size cannot exceed parent size")

    if child_overlap < 0 or child_overlap >= child_size:
        raise ValueError("Invalid child overlap")

    sections = []
    current_title = "Document"
    current_units = []

    def flush_section():
        nonlocal current_units

        if current_units:
            sections.append((current_title, current_units))
            current_units = []

    for page in document.pages:
        current_units.append(f"[Page {page.page_number}]")

        for block in page.blocks:
            if not block.text.strip():
                continue

            if block.block_type == "table":
                rows = block.table_rows

                if rows:
                    current_units.extend(
                        _format_table_units(rows, child_size)
                    )
                else:
                    current_units.append(block.text.strip())

                continue

            paragraphs = [
                paragraph.strip()
                for paragraph in re.split(
                    r"\n\s*\n",
                    block.text.strip()
                )
                if paragraph.strip()
            ]

            for paragraph in paragraphs:
                if _is_heading(paragraph):
                    # Keep page markers with the section that follows them.
                    pending_page_markers = []

                    while (
                        current_units
                        and current_units[-1].startswith("[Page ")
                    ):
                        pending_page_markers.insert(
                            0,
                            current_units.pop()
                        )

                    # Every section must retain its source page.
                    if not pending_page_markers:
                        pending_page_markers.append(
                            f"[Page {page.page_number}]"
                        )

                    flush_section()
                    current_units.extend(pending_page_markers)

                    current_title = re.sub(
                        r"^#{1,6}\s*",
                        "",
                        paragraph
                    ).strip()

                else:
                    current_units.append(paragraph)

    flush_section()

    parents = []
    children = []

    for title, units in sections:
        parent_content = _pack_structured_units(
            units,
            parent_size
        )

        for parent_content in parent_content:
            parent = ParentSection(
                parent_index=len(parents),
                title=title,
                content=parent_content
            )
            parents.append(parent)

            child_contents = _pack_structured_units(
                parent_content.split("\n\n"),
                child_size,
                child_overlap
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



