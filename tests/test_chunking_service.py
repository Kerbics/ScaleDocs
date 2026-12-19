from app.services.chunking_service import (
    build_hierarchical_chunks,
    chunk_text,
)


def test_hierarchical_chunking_preserves_heading_relationships():
    text = (
        "# EXPERIENCE\n\n"
        "Worked on ingestion services and APIs.\n\n"
        "Built asynchronous processing pipelines.\n\n"
        "# EDUCATION\n\n"
        "Completed a degree in computer science."
    )

    parents, children = build_hierarchical_chunks(text)

    assert len(parents) == 2
    assert parents[0].title == "EXPERIENCE"
    assert parents[1].title == "EDUCATION"

    assert children
    assert all(
        child.parent_index in {parent.parent_index for parent in parents}
        for child in children
    )


def test_long_content_is_split_into_parent_and_child_chunks():
    text = "\n\n".join(
        f"Paragraph {i}: " + ("backend ingestion and processing " * 30)
        for i in range(20)
    )

    parents, children = build_hierarchical_chunks(text)

    assert len(parents) > 1
    assert len(children) >= len(parents)
    assert all(len(parent.content) <= 2200 for parent in parents)
    assert all(len(child.content) <= 850 for child in children)


def test_empty_input_returns_no_chunks():
    parents, children = build_hierarchical_chunks("   \n\n ")

    assert parents == []
    assert children == []


def test_invalid_chunk_configuration_is_rejected():
    import pytest

    with pytest.raises(ValueError):
        build_hierarchical_chunks("Some text", child_size=2500)


def test_existing_chunk_text_behavior_remains_available():
    chunks = chunk_text("A " * 1000)

    assert chunks
    assert all(isinstance(chunk, str) for chunk in chunks)