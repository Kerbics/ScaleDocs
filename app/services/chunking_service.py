import re

def clean_text(text: str) -> str:
    
    # Normalize line brea
    text = text.replace("\r\n", "\n").replace("\r", "\n")

    # Remove excessive spaces
    text = re.sub(r"[ \t]+"," ", text)

    # Remove excessive blank lines
    text = re.sub(r"\n{3,}","\n\n", text)

    return text.strip()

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



