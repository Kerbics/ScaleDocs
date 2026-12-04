import os
import redis

from app.core.config import settings
from app.db.database import SessionLocal
from app.db.locks import document_lock
from app.models.document import Document, IngestionJob
from app.services.vector_service import delete_document_vectors


def delete_document_messages(document_id: str) -> None:
    redis_client = redis.Redis.from_url(
        settings.REDIS_URL,
        decode_responses=True
    )

    try:
        stream = settings.REDIS_STREAM_NAME
        group = settings.REDIS_CONSUMER_GROUP

        messages = redis_client.xrange(stream)

        for message_id, data in messages:
            if data.get("document_id") == document_id:
                redis_client.xack(stream, group, message_id)
                redis_client.xdel(stream, message_id)

    finally:
        redis_client.close()

def delete_document(document_id: str) -> bool:

    with document_lock(document_id):

        db=SessionLocal()

        try:
            document = db.query(Document).filter(
                Document.id == document_id
            ).first()

            if not document:
                return False

            storage_path = document.storage_path

            # Hide the document from search immediately.
            document.status = "deleting"
            db.commit()

        finally:
            db.close()

        # Remove pending Redis messages
        delete_document_messages(document_id)

        # Remove all associated Qdrant vectors
        delete_document_vectors(document_id)

        # Remove the uploaded file
        if os.path.exists(storage_path):
            os.remove(storage_path)

        # Delete PostgreSQL records last.
        db = SessionLocal()

        try:
            db.query(IngestionJob).filter(
                IngestionJob.document_id == document_id
            ).delete(synchronize_session=False)

            document = db.query(Document).filter(
                Document.id == document_id
            ).first()

            if document:
                db.delete(document)

            db.commit()

        except Exception:
            db.rollback()
            raise

        finally:
            db.close()

    return True