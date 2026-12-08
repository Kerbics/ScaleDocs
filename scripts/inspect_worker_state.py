import setup
import redis

from app.core.config import settings
from app.db.database import SessionLocal
from app.models.document import Document, IngestionJob


def inspect_database():
    db = SessionLocal()

    try:
        jobs = (
            db.query(IngestionJob, Document)
            .join(Document, IngestionJob.document_id == Document.id)
            .order_by(IngestionJob.created_at.desc())
            .limit(10)
            .all()
        )

        print("\n=== RECENT INGESTION JOBS ===")

        for job, document in jobs:
            print(
                f"Job: {job.id} | "
                f"Document: {document.id} | "
                f"Job status: {job.status} | "
                f"Document status: {document.status} | "
                f"Attempts: {job.attempts}"
            )

    finally:
        db.close()


def inspect_redis():
    client = redis.Redis.from_url(
        settings.REDIS_URL,
        decode_responses=True
    )

    try:
        stream = settings.REDIS_STREAM_NAME
        group = settings.REDIS_CONSUMER_GROUP

        print("\n=== REDIS STREAM ===")

        messages = client.xrevrange(stream, count=10)

        for message_id, data in messages:
            print(f"Message: {message_id} | Data: {data}")

        print("\n=== PENDING MESSAGES ===")
        print(client.xpending(stream, group))

    finally:
        client.close()


if __name__ == "__main__":
    inspect_database()
    inspect_redis()