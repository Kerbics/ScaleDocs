import hashlib
import uuid

import pytest

from app.models.document import DocumentChunk, DocumentSection
from app.services.chunking_service import ParentSection, ChildChunk
from app.workers import ingestion_worker as worker


class FakeQuery:
    def __init__(self, model, session):
        self.model = model
        self.session = session

    def filter(self, *args):
        return self

    def delete(self, synchronize_session=False):
        self.session.deleted_models.append(self.model)


class FakeSession:
    def __init__(self):
        self.deleted_models = []
        self.added = []
        self.committed = False
        self.rolled_back = False

    def query(self, model):
        return FakeQuery(model, self)

    def add_all(self, objects):
        self.added.extend(objects)

    def add(self, obj):
        self.added.append(obj)

    def flush(self):
        for obj in self.added:
            if isinstance(obj, DocumentSection) and not obj.id:
                obj.id = str(uuid.uuid4())

    def commit(self):
        self.committed = True

    def rollback(self):
        self.rolled_back = True

    def close(self):
        pass


def test_parent_sections_and_children_are_persisted(monkeypatch):
    fake_db = FakeSession()
    monkeypatch.setattr(worker, "SessionLocal", lambda: fake_db)

    parents = [
        ParentSection(
            parent_index=0,
            title="Summary",
            content="Python developer with RAG experience."
        ),
        ParentSection(
            parent_index=1,
            title="Experience",
            content="Worked on enterprise ingestion systems."
        ),
    ]

    children = [
        ChildChunk(
            chunk_index=0,
            parent_index=0,
            content="Python developer with RAG experience."
        ),
        ChildChunk(
            chunk_index=1,
            parent_index=1,
            content="Worked on enterprise ingestion systems."
        ),
    ]

    worker.save_document_chunks("doc-1", parents, children)

    sections = [
        obj for obj in fake_db.added
        if isinstance(obj, DocumentSection)
    ]

    chunks = [
        obj for obj in fake_db.added
        if isinstance(obj, DocumentChunk)
    ]

    assert len(sections) == 2
    assert len(chunks) == 2

    assert sections[0].title == "Summary"
    assert sections[1].title == "Experience"

    assert chunks[0].parent_id == sections[0].id
    assert chunks[1].parent_id == sections[1].id

    assert [chunk.chunk_index for chunk in chunks] == [0, 1]

    expected_hash = hashlib.sha256(
        children[0].content.encode("utf-8")
    ).hexdigest()

    assert chunks[0].content_hash == expected_hash
    assert fake_db.committed
    assert not fake_db.rolled_back


def test_reingestion_deletes_previous_sections_and_chunks(monkeypatch):
    fake_db = FakeSession()
    monkeypatch.setattr(worker, "SessionLocal", lambda: fake_db)

    parents = [
        ParentSection(
            parent_index=0,
            title="Summary",
            content="Updated content."
        )
    ]

    children = [
        ChildChunk(
            chunk_index=0,
            parent_index=0,
            content="Updated content."
        )
    ]

    worker.save_document_chunks("doc-1", parents, children)

    assert DocumentChunk in fake_db.deleted_models
    assert DocumentSection in fake_db.deleted_models
    assert fake_db.committed


def test_missing_parent_rolls_back_transaction(monkeypatch):
    fake_db = FakeSession()
    monkeypatch.setattr(worker, "SessionLocal", lambda: fake_db)

    parents = [
        ParentSection(
            parent_index=0,
            title="Summary",
            content="Some content."
        )
    ]

    children = [
        ChildChunk(
            chunk_index=0,
            parent_index=99,
            content="Orphan child."
        )
    ]

    with pytest.raises(ValueError, match="Missing parent section"):
        worker.save_document_chunks("doc-1", parents, children)

    assert fake_db.rolled_back
    assert not fake_db.committed