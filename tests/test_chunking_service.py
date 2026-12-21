from types import SimpleNamespace

from app.services.chunking_service import (
    build_hierarchical_chunks,
    build_structured_hierarchical_chunks,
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


def test_structured_chunking_preserves_headings_and_pages():
    document = SimpleNamespace(
        pages=[
            SimpleNamespace(
                page_number=1,
                blocks=[
                    SimpleNamespace(
                        block_type="text",
                        text="EXPERIENCE",
                        table_rows=[],
                    ),
                    SimpleNamespace(
                        block_type="text",
                        text="Built document ingestion pipelines.",
                        table_rows=[],
                    ),
                ],
            ),
            SimpleNamespace(
                page_number=2,
                blocks=[
                    SimpleNamespace(
                        block_type="text",
                        text="EDUCATION",
                        table_rows=[],
                    ),
                    SimpleNamespace(
                        block_type="text",
                        text="Studied computer science.",
                        table_rows=[],
                    ),
                ],
            ),
        ]
    )

    parents, children = build_structured_hierarchical_chunks(document)

    assert len(parents) == 2
    assert parents[0].title == "EXPERIENCE"
    assert parents[1].title == "EDUCATION"

    assert "[Page 1]" in parents[0].content
    assert "[Page 2]" in parents[1].content

    assert children
    assert all(
        child.parent_index in {parent.parent_index for parent in parents}
        for child in children
    )


def test_structured_chunking_preserves_table_rows_and_headers():
    rows = [
        ["Name", "Department", "Experience"],
        ["Abhinav", "Engineering", "1 year"],
        ["Alex", "Research", "2 years"],
        ["Sam", "Operations", "3 years"],
    ]

    document = SimpleNamespace(
        pages=[
            SimpleNamespace(
                page_number=1,
                blocks=[
                    SimpleNamespace(
                        block_type="table",
                        text="\n".join(" | ".join(row) for row in rows),
                        table_rows=rows,
                    )
                ],
            )
        ]
    )

    parents, children = build_structured_hierarchical_chunks(
        document,
        parent_size=300,
        child_size=100,
        child_overlap=0,
    )

    combined_content = "\n".join(
        child.content for child in children
    )

    for row in rows:
        assert " | ".join(row) in combined_content

    assert all(
        child.parent_index in {parent.parent_index for parent in parents}
        for child in children
    )


def test_structured_chunking_rejects_invalid_configuration():
    import pytest

    document = SimpleNamespace(pages=[])

    with pytest.raises(ValueError):
        build_structured_hierarchical_chunks(
            document,
            child_size=2500,
        )

def test_structured_chunking_preserves_overlap():
    document = SimpleNamespace(
        pages=[
            SimpleNamespace(
                page_number=1,
                blocks=[
                    SimpleNamespace(
                        block_type="text",
                        text="alpha",
                        table_rows=[],
                    ),
                    SimpleNamespace(
                        block_type="text",
                        text="beta",
                        table_rows=[],
                    ),
                    SimpleNamespace(
                        block_type="text",
                        text="gamma",
                        table_rows=[],
                    ),
                ],
            )
        ]
    )

    _, children = build_structured_hierarchical_chunks(
        document,
        parent_size=500,
        child_size=18,
        child_overlap=7,
    )

    assert len(children) > 1

    assert any(
        children[index].content.split("\n\n")[-1]
        == children[index + 1].content.split("\n\n")[0]
        for index in range(len(children) - 1)
    )