from unittest.mock import MagicMock, patch

import pytest

from app.services import rag_service


@pytest.fixture
def search_results():
    return [
        {
            "document_id": "doc-1",
            "chunk_index": 0,
            "content": "Hybrid search combines keyword and semantic retrieval.",
            "rrf_score": 0.032,
        },
        {
            "document_id": "doc-2",
            "chunk_index": 2,
            "content": "RRF combines ranked search results.",
            "rrf_score": 0.025,
        }
    ]

@pytest.fixture
def mock_documents():
    return [
        MagicMock(id="doc-1", filename="search_architecture.md"),
        MagicMock(id="doc-2", filename="ranking.md"),
    ]

@patch("app.services.rag_service.generate_answer")
@patch("app.services.rag_service.SessionLocal")
@patch("app.services.rag_service.hybrid_search")
def test_successful_answer(mock_search, mock_session, mock_llm,
                           search_results, mock_documents):
    mock_search.return_value = search_results

    db = MagicMock()
    mock_session.return_value = db
    db.query.return_value.filter.return_value.all.return_value = mock_documents

    mock_llm.return_value = (
        "Hybrid search combines keyword and semantic retrieval. [S1]"
    )

    result = rag_service.ask_documents("What is hybrid search?")

    assert result["answer"].endswith("[S1]")
    assert len(result["sources"]) == 2
    assert result["sources"][0]["filename"] == "search_architecture.md"
    assert result["sources"][0]["source_id"] == "S1"
    mock_llm.assert_called_once()
    db.close.assert_called_once()


@patch("app.services.rag_service.hybrid_search")
def test_no_search_results(mock_search):
    mock_search.return_value = []

    result = rag_service.ask_documents("Unknown topic")

    assert result["answer"] == rag_service.NO_CONTEXT_ANSWER
    assert result["sources"] == []


@patch("app.services.rag_service.generate_answer")
@patch("app.services.rag_service.SessionLocal")
@patch("app.services.rag_service.hybrid_search")
def test_missing_documents_are_excluded(
    mock_search, mock_session, mock_llm, search_results
):
    mock_search.return_value = search_results

    db = MagicMock()
    mock_session.return_value = db
    db.query.return_value.filter.return_value.all.return_value = [
        MagicMock(id="doc-1", filename="search_architecture.md")
    ]

    mock_llm.return_value = "Hybrid search combines two methods. [S1]"

    result = rag_service.ask_documents("What is hybrid search?")

    assert len(result["sources"]) == 1
    assert result["sources"][0]["document_id"] == "doc-1"
    mock_llm.assert_called_once()


@patch("app.services.rag_service.generate_answer")
@patch("app.services.rag_service.SessionLocal")
@patch("app.services.rag_service.hybrid_search")
def test_invalid_citation_returns_fallback(
    mock_search, mock_session, mock_llm, search_results, mock_documents
):
    mock_search.return_value = search_results

    db = MagicMock()
    mock_session.return_value = db
    db.query.return_value.filter.return_value.all.return_value = mock_documents

    mock_llm.return_value = "Hybrid search works. [S99]"

    result = rag_service.ask_documents("What is hybrid search?")

    assert result["answer"] == rag_service.NO_CONTEXT_ANSWER


@patch("app.services.rag_service.generate_answer")
@patch("app.services.rag_service.SessionLocal")
@patch("app.services.rag_service.hybrid_search")
def test_empty_llm_response(
    mock_search, mock_session, mock_llm, search_results, mock_documents
):
    mock_search.return_value = search_results

    db = MagicMock()
    mock_session.return_value = db
    db.query.return_value.filter.return_value.all.return_value = mock_documents

    mock_llm.return_value = "   "

    result = rag_service.ask_documents("What is hybrid search?")

    assert result["answer"] == rag_service.NO_CONTEXT_ANSWER


@patch("app.services.rag_service.generate_answer")
@patch("app.services.rag_service.SessionLocal")
@patch("app.services.rag_service.hybrid_search")
def test_llm_unavailable_propagates(
    mock_search, mock_session, mock_llm, search_results, mock_documents
):
    mock_search.return_value = search_results

    db = MagicMock()
    mock_session.return_value = db
    db.query.return_value.filter.return_value.all.return_value = mock_documents

    mock_llm.side_effect = rag_service.LLMUnavailableError(
        "Could not connect to Ollama."
    )

    with pytest.raises(rag_service.LLMUnavailableError):
        rag_service.ask_documents("What is hybrid search?")

@patch("app.services.rag_service.generate_answer")
@patch("app.services.rag_service.SessionLocal")
@patch("app.services.rag_service.hybrid_search")
def test_multiple_valid_citations_are_preserved(
    mock_search, mock_session, mock_llm, search_results, mock_documents
):
    mock_search.return_value = search_results

    db = MagicMock()
    mock_session.return_value = db
    db.query.return_value.filter.return_value.all.return_value = mock_documents

    mock_llm.return_value = (
        "Hybrid search combines keyword and semantic retrieval [S1]. "
        "RRF combines ranked results [S2]."
    )

    result = rag_service.ask_documents("What is hybrid search?")

    assert "[S1]" in result["answer"]
    assert "[S2]" in result["answer"]
    assert result["answer"] != rag_service.NO_CONTEXT_ANSWER

@patch("app.services.rag_service.generate_answer")
@patch("app.services.rag_service.SessionLocal")
@patch("app.services.rag_service.hybrid_search")
def test_context_respects_character_limit(
    mock_search, mock_session, mock_llm,
    search_results, mock_documents, monkeypatch
):
    monkeypatch.setattr(
        rag_service,
        "MAX_CONTEXT_CHARS",
        100,
    )

    mock_search.return_value = search_results

    db = MagicMock()
    mock_session.return_value = db
    db.query.return_value.filter.return_value.all.return_value = mock_documents

    mock_llm.return_value = "Answer based on the supplied context [S1]."

    result = rag_service.ask_documents("What is hybrid search?")

    context = mock_llm.call_args.kwargs["context"]

    assert len(context) <= 350
    assert len(context) > 0
    assert len(result["sources"]) == 1
    assert result["sources"][0]["content"] in context
    assert "[Content truncated]" in context