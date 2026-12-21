import asyncio
from types import SimpleNamespace
from unittest.mock import Mock

from app.services import embedding_service
from app.workers import ingestion_worker as worker


class FakeRedis:

    def __init__(self, claimed_messages=None):
        self.acks = []
        self.claim_calls = []
        self.claimed_messages = claimed_messages or []
        self.claim_called = False

    async def xack(self, stream, group, message_id):
        self.acks.append((stream, group, message_id))
        return 1

    async def xautoclaim(self, **kwargs):
        self.claim_calls.append(kwargs)

        if not self.claim_called:
            self.claim_called = True
            return "0-0", self.claimed_messages, []

        return "0-0", [], []

def run(coro):
    return asyncio.run(coro)

def test_completed_job_is_acknowledged(monkeypatch):
    redis = FakeRedis()

    monkeypatch.setattr(
        worker,
        "get_job_state",
        lambda job_id, document_id: {
            "attempts": 1,
            "job_status": "completed",
            "document_status": "completed"
        },
    )

    run(worker.handle_message(
        redis,
        "test-stream",
        "2-0",
        {"job_id": "job-1", "document_id": "doc-1"},
    ))

    assert len(redis.acks) == 1
    assert redis.acks[0][2] == "2-0"

def test_failed_processing_moves_job_to_retrying(monkeypatch):
    redis = FakeRedis()
    retry_calls = []

    state = {
        "attempts": 1,
        "job_status": "processing",
        "document_status": "processing",
    }

    monkeypatch.setattr(
        worker,
        "get_job_state",
        lambda job_id, document_id: state,
    )

    async def fail_processing(message_id, data):
        raise RuntimeError("Intentional test failure")

    monkeypatch.setattr(worker, "process_message", fail_processing)

    monkeypatch.setattr(
        worker,
        "retry_job",
        lambda job_id, document_id: retry_calls.append(
            (job_id, document_id)
        ),
    )

    run(worker.handle_message(
        redis,
        "test-stream",
        "3-0",
        {"job_id": "job-3", "document_id": "doc-3"},
    ))

    assert retry_calls == [("job-3", "doc-3")]
    assert redis.acks == []


def test_max_attempts_marks_job_failed(monkeypatch):
    redis = FakeRedis()
    fail_calls =[]

    monkeypatch.setattr(
        worker,
        "get_job_state",
        lambda job_id, document_id: {
            "attempts": worker.settings.MAX_JOB_ATTEMPTS,
            "job_status": "retrying",
            "document_status": "retrying",
        },
    )

    monkeypatch.setattr(
        worker,
        "fail_job",
        lambda job_id, document_id: fail_calls.append(
            (job_id, document_id)
        ),
    )

    run(worker.handle_message(
        redis,
        "test-stream",
        "4-0",
        {"job_id": "job-4", "document_id": "doc-4"},
    ))

    assert fail_calls == [("job-4", "doc-4")]
    assert len(redis.acks) == 1


def test_deleting_document_message_is_acknowledged(monkeypatch):
    redis = FakeRedis()


    monkeypatch.setattr(
        worker,
        "get_job_state",
        lambda job_id, document_id: {
            "attempts": 1,
            "job_status": "processing",
            "document_status": "deleting",
        },
    )

    run(worker.handle_message(
        redis,
        "test-stream",
        "5-0",
        {"job_id": "job-5", "document_id": "doc-5"},
    ))

    assert len(redis.acks) == 1


def test_pending_message_is_reclaimed_and_processed(monkeypatch):
    message = (
        "6-0",
        {"job_id": "job-6", "document_id": "doc-6"},
    )

    redis = FakeRedis(claimed_messages=[message])
    processed = []

    

    monkeypatch.setattr(
        worker,
        "get_job_state",
        lambda job_id, document_id: {
            "attempts": 1,
            "job_status": "retrying",
            "document_status": "retrying",
        },
    )

    async def successful_processing(message_id, data):
        processed.append((message_id, data))

    monkeypatch.setattr(
        worker,
        "process_message",
        successful_processing,
    )

    run(worker.recover_pending_messages(redis))

    assert len(redis.claim_calls) == 1
    assert redis.claim_calls[0]["min_idle_time"] == 300000
    assert processed == [message]
    assert len(redis.acks) == 1
    assert redis.acks[0][2] == "6-0"

def test_stale_message_is_acknowledged(monkeypatch):
    redis = FakeRedis()

    monkeypatch.setattr(
        worker,
        "get_job_state",
        lambda job_id, document_id: None,
    )

    run(worker.handle_message(
        redis,
        "test-stream",
        "7-0",
        {"job_id": "deleted-job", "document_id": "deleted-doc"},
    ))

    assert len(redis.acks) == 1
    assert redis.acks[0][2] == "7-0"

def _run_extraction_routing_case(monkeypatch, content_type):
    extracted_document = SimpleNamespace(
        pages=[
            SimpleNamespace(
                page_number=1,
                blocks=[
                    SimpleNamespace(
                        text="PDF extracted content",
                        block_type="text",
                        table_rows=[],
                    )
                ],
            )
        ]
    )

    pdf_extractor = Mock(return_value=extracted_document)

    text_extractor = Mock(
        return_value="Sample document content for testing extraction routing."
    )

    parents = [
        SimpleNamespace(
            parent_index=0,
            title="Document",
            content="Sample document content",
        )
    ]

    child_chunks = [
        SimpleNamespace(
            chunk_index=0,
            parent_index=0,
            content="Sample document content",
        )
    ]

    structured_chunker = Mock(
        return_value=(parents, child_chunks)
    )

    standard_chunker = Mock(
        return_value=(parents, child_chunks)
    )

    monkeypatch.setattr(
        worker,
        "start_job_processing",
        lambda job_id, document_id: True,
    )

    monkeypatch.setattr(
        worker,
        "get_document_details",
        lambda document_id: {
            "storage_path": "uploads/test_document",
            "content_type": content_type,
        },
    )

    monkeypatch.setattr(
        worker, "extract_pdf_layout", pdf_extractor
    )
    monkeypatch.setattr(
        worker, "extract_text", text_extractor
    )

    monkeypatch.setattr(
        worker,
        "build_structured_hierarchical_chunks",
        structured_chunker,
    )
    monkeypatch.setattr(
        worker,
        "build_hierarchical_chunks",
        standard_chunker,
    )

    monkeypatch.setattr(
        worker, "save_document_chunks", lambda *args: None
    )
    monkeypatch.setattr(
        worker, "store_embeddings", lambda **kwargs: None
    )
    monkeypatch.setattr(
        worker, "count_document_chunks", lambda document_id: 1
    )
    monkeypatch.setattr(
        worker, "count_document_vectors", lambda document_id: 1
    )
    monkeypatch.setattr(
        worker,
        "complete_job",
        lambda job_id, document_id: None,
    )

    monkeypatch.setattr(
        embedding_service,
        "generate_embeddings",
        lambda chunks: [[0.1] * 384 for _ in chunks],
    )

    run(
        worker._process_message(
            "test-message",
            {
                "job_id": "test-job",
                "document_id": "test-document",
            },
        )
    )

    return (
        pdf_extractor,
        text_extractor,
        structured_chunker,
        standard_chunker,
        extracted_document,
    )


def test_pdf_uses_layout_aware_extraction(monkeypatch):
    (
        pdf_extractor,
        text_extractor,
        structured_chunker,
        standard_chunker,
        extracted_document,
    ) = _run_extraction_routing_case(
        monkeypatch,
        "application/pdf",
    )

    pdf_extractor.assert_called_once_with(
        "uploads/test_document"
    )
    text_extractor.assert_not_called()

    structured_chunker.assert_called_once_with(
        extracted_document
    )
    standard_chunker.assert_not_called()


def test_txt_uses_standard_extraction(monkeypatch):
    (
        pdf_extractor,
        text_extractor,
        structured_chunker,
        standard_chunker,
        _,
    ) = _run_extraction_routing_case(
        monkeypatch,
        "text/plain",
    )

    pdf_extractor.assert_not_called()

    text_extractor.assert_called_once_with(
        "uploads/test_document",
        "text/plain",
    )

    standard_chunker.assert_called_once_with(
        "Sample document content for testing extraction routing."
    )
    structured_chunker.assert_not_called()


def test_docx_uses_standard_extraction(monkeypatch):
    content_type = (
        "application/vnd.openxmlformats-officedocument."
        "wordprocessingml.document"
    )

    (
        pdf_extractor,
        text_extractor,
        structured_chunker,
        standard_chunker,
        _,
    ) = _run_extraction_routing_case(
        monkeypatch,
        content_type,
    )

    pdf_extractor.assert_not_called()

    text_extractor.assert_called_once_with(
        "uploads/test_document",
        content_type,
    )

    standard_chunker.assert_called_once_with(
        "Sample document content for testing extraction routing."
    )
    structured_chunker.assert_not_called()