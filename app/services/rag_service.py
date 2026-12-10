import re

from app.db.database import SessionLocal
from app.models.document import Document
from app.services.search_service import hybrid_search
from app.services.llm_service import (
    generate_answer,
    LLMUnavailableError,
)

NO_CONTEXT_ANSWER = (
    "I couldn't find any relevant information in the uploaded documents "
    "to answer this question."
)

MAX_CONTEXT_CHARS = 12_000

def ask_documents(
        query: str,
        limit: int = 5,
        document_id: str | None = None,
) -> dict:

    results = hybrid_search(
        query=query,
        limit=limit,
        document_id=document_id,
        candidate_limit=max(limit * 2, 10),
    )

    if not results:
        return {
            "question": query,
            "answer": NO_CONTEXT_ANSWER,
            "sources": [],
        }

    # Fetch filenames from PostgreSQL
    document_ids = {
        str(result["document_id"])
        for result in results
    }

    db = SessionLocal()

    try:
        documents = db.query(
            Document.id,
            Document.filename,
        ).filter(
            Document.id.in_(document_ids),
            Document.status == "completed",
        ).all()

        filenames = {
            str(doc.id): doc.filename
            for doc in documents
        }

    finally:
        db.close()

    sources = []
    context_parts = []
    context_length = 0

    for result in results:
        doc_id = str(result["document_id"])

        # Do not include a source whose document is no longer available.
        filename = filenames.get(doc_id)

        if filename is None:
            continue

        source_id = f"S{len(sources) + 1}"

        prefix = (
            f"[{source_id}]\n"
            f"Filename: {filename}\n"
            f"Chunk: {result['chunk_index']}\n"
            f"Content:\n"
        )

        separator = "\n\n" if context_parts else ""

        remaining_chars = (
            MAX_CONTEXT_CHARS
            - context_length
            - len(separator)
        )

        available_content_chars = remaining_chars - len(prefix)

        if available_content_chars <= 0:
            break

        content = result["content"]
        truncated = False

        if len(content) > available_content_chars:
            marker = "\n[Content truncated]"

            if available_content_chars >= len(marker):
                content = (
                    content[:available_content_chars - len(marker)]
                    + marker
                )
            else:
                content = content[:available_content_chars]

            truncated = True

        sources.append({
            "source_id": source_id,
            "document_id": doc_id,
            "filename": filename,
            "chunk_index": result["chunk_index"],
            "content": content,
            "rrf_score": result["rrf_score"],
        })

        context_part = prefix + content
        context_parts.append(context_part)

        context_length += len(separator) + len(context_part)

        if truncated:
            break
        
    if not sources:
        return {
            "question": query,
            "answer": NO_CONTEXT_ANSWER,
            "sources": [],
        }

    context = "\n\n".join(context_parts)

    answer = generate_answer(
        question=query,
        context=context,
    )

    if not answer or not answer.strip():
        answer = NO_CONTEXT_ANSWER

    # Validate all citations against the supplied sources.
    valid_source_ids = {
        source["source_id"]
        for source in sources
    }

    cited_source_ids = set(
        re.findall(r"\[(S\d+)\]", answer)
    )

    invalid_source_ids = cited_source_ids - valid_source_ids

    if invalid_source_ids:
        answer = NO_CONTEXT_ANSWER
    else:
        answer = re.sub(r" {2,}", " ", answer).strip()

    return {
        "question": query,
        "answer": answer,
        "sources": sources,
    }
