import asyncio 
import hashlib
import multiprocessing
import os
import uuid

import redis
from redis.asyncio import Redis

import setup

from app.core.config import settings
from app.db.database import SessionLocal
from app.models.document import Document, IngestionJob, DocumentChunk
from app.services.vector_service import count_document_vectors
from app.workers.ingestion_worker import handle_message


def worker_process(worker_number: int, ready_event, stream_name):
    async def run():
        client = Redis.from_url(
            settings.REDIS_URL,
            decode_responses=True
        )

        try:
            consumer = (
                f"duplicate-test-{worker_number}-{os.getpid()}"
            )

            print(f"Worker {worker_number} waiting...")

            ready_event.set()

            messages = await client.xreadgroup(
                groupname=settings.REDIS_CONSUMER_GROUP,
                consumername=consumer,
                streams={stream_name: ">"},
                count=1,
                block=30000
            )

            if not messages:
                raise TimeoutError("No message received")

            stream, entries = messages[0]

            for message_id, data in entries:
                print(
                    f"Worker {worker_number} received "
                    f"message {message_id}"
                )

                await handle_message(
                    client,
                    stream,
                    message_id,
                    data
                )
        finally:
            await client.aclose()

    asyncio.run(run())

def create_test_document():
    unique_id = str(uuid.uuid4())

    content = (
        f"ScaleDocs duplicate delivery test. "
        f"Unique indentifier: {unique_id}. "
        "This document tests Redis duplicate message delivery, "
        "PostgreSQL advisory locks, worker coordination, "
        "and idempotent ingestion. "
    ) * 30

    os.makedirs(settings.UPLOAD_DIR, exist_ok=True)

    filename = f"duplicate_test_{unique_id}.txt"

    storage_path = os.path.join(
        settings.UPLOAD_DIR,
        filename
    )

    with open(storage_path, "w", encoding="utf-8") as file:
        file.write(content)

    document_id = str(uuid.uuid4())
    job_id = str(uuid.uuid4())

    db = SessionLocal()

    try:
        document = Document(
            id=document_id,
            filename=filename,
            content_type="text/plain",
            storage_path=storage_path,
            sha256=hashlib.sha256(
                content.encode("utf-8")
            ).hexdigest(),
            status="queued"
        )

        job = IngestionJob(
            id=job_id,
            document_id=document_id,
            status="queued",
            attempts=0
        )

        db.add(document)
        db.add(job)
        db.commit()

    except Exception:
        db.rollback()
        raise

    finally:
        db.close()

    return {
        "document_id": document_id,
        "job_id": job_id,
        "storage_path": storage_path
    }

def main():
    test_stream = (
        f"{settings.REDIS_STREAM_NAME}:duplicate-test:{uuid.uuid4().hex}"
    )
    client = redis.Redis.from_url(
        settings.REDIS_URL,
        decode_responses=True
    )

    workers = []

    try:
        try:
            client.xgroup_create(
                test_stream,
                settings.REDIS_CONSUMER_GROUP,
                id="0",
                mkstream=True
            )
        except redis.exceptions.ResponseError as exc:
            if "BUSYGROUP" not in str(exc):
                raise

        document = create_test_document()

        document_id = document["document_id"]
        job_id = document["job_id"]

        print("\nCreated test document:")
        print(f"Document ID: {document_id}")
        print(f"Job ID: {job_id}")

        context = multiprocessing.get_context("spawn")

        ready_events = [
            context.Event(),
            context.Event()
        ]

        workers = [
            context.Process(
                target=worker_process,
                args=(
                    number, 
                    ready_events[number - 1],
                    test_stream
                )
            )
            for number in range(1, 3)
        ]

        for worker in workers:
            worker.start()

        for event in ready_events:
            if not event.wait(timeout=30):
                raise TimeoutError("Workers did not become ready")


        # Publish two messages for the SAME job and document.
        payload ={
            "job_id": job_id,
            "document_id": document_id
        }

        message_ids = [
            client.xadd(test_stream, payload),
            client.xadd(test_stream, payload)
        ]

        print("\nPublished duplicate messages:")
        for message_id in message_ids:
            print(message_id)

        print("\nWaiting for workers...")

        for worker in workers:
            worker.join(timeout=180)

        for worker in workers:
            if worker.is_alive():
                raise TimeoutError(
                    "A worker exceeded 180 seconds"
                )

            if worker.exitcode != 0:
                raise RuntimeError(
                    f"Worker exited with code {worker.exitcode}"
                )

        # Verify database and vector storage.
        db = SessionLocal()

        try:
            doc = db.query(Document).filter(
                Document.id == document_id
            ).one()

            job = db.query(IngestionJob).filter(
                IngestionJob.id == job_id
            ).one()

            chunks = db.query(DocumentChunk).filter(
                DocumentChunk.document_id == document_id
            ).all()

            postgres_count = len(chunks)

            distinct_indexes = len({
                chunk.chunk_index for chunk in chunks
            })

            qdrant_count = count_document_vectors(document_id)

            print("\n--- Final verification ---")
            print(f"Document status: {doc.status}")
            print(f"Job status: {job.status}")
            print(f"Job attempts: {job.attempts}")
            print(f"PostgreSQL chunks: {postgres_count}")
            print(f"Distinct chunk indexes: {distinct_indexes}")
            print(f"Qdrant vectors: {qdrant_count}")

            assert doc.status == "completed"
            assert job.status == "completed"

            # Only one worker should start actual ingestion.
            assert job.attempts == 1, (
                f"Expected 1 attempt, got {job.attempts}"
            )

            assert postgres_count > 0
            assert distinct_indexes == postgres_count
            assert postgres_count == qdrant_count

        finally:
            db.close()

        # Verify both messages were acknowledged.
        print("\n--- Redis acknowledgement verification ---")

        for message_id in message_ids:
            pending = client.xpending_range(
                test_stream,
                settings.REDIS_CONSUMER_GROUP,
                min=message_id,
                max=message_id,
                count=1
            )

            assert not pending, (
                f"Message still pending: {message_id}"
            )

            print(f"Acknowledged: {message_id}")

        print("\nDuplicate delivery test PASSED.")

    finally:
        for worker in workers:
            if worker.is_alive():
                worker.terminate()
                worker.join()

        client.delete(test_stream)
        client.close()

if __name__ == "__main__":
    multiprocessing.freeze_support()
    main()

