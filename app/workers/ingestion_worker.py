import asyncio
import os
import socket
import hashlib

from redis.asyncio import Redis

from app.core.config import settings
from app.core.redis import close_redis, get_redis

from app.db.database import SessionLocal
from app.db.locks import document_lock
from app.models.document import (
    Document,
    IngestionJob,
    DocumentChunk,
    DocumentSection
)

from app.services.ingestion_service import extract_text, extract_pdf_layout
from app.services.chunking_service import (
    build_hierarchical_chunks,
    build_structured_hierarchical_chunks,
)
from app.services.vector_service import (
    create_collection,
    store_embeddings,
    count_document_vectors
    )

CONSUMER_NAME = f"{socket.gethostname()}-{os.getpid()}"

async def _process_message(message_id: str, data:dict) -> None:
    job_id = data.get("job_id")
    document_id = data.get("document_id")

    if not job_id or not document_id:
        raise ValueError(f"Invalid message payload: {data}")

    if not start_job_processing(job_id, document_id):
        print(f"Skipping ingestion for unavailable document: {document_id}")
        return

    document = get_document_details(document_id)
    content_type = document["content_type"]

    if (
        content_type
        and content_type.lower().split(";")[0].strip()
        == "application/pdf"
    ):
        extracted_document = extract_pdf_layout(
            document["storage_path"]
        )

        if not extracted_document.pages or not any(
            block.text.strip()
            for page in extracted_document.pages
            for block in page.blocks
        ):
            raise ValueError(
                "No text could be extracted from document"
            )

        parents, child_chunks = build_structured_hierarchical_chunks(
            extracted_document
        )

    else:
        extracted_text = extract_text(
            document["storage_path"],
            content_type
        )

        if not extracted_text.strip():
            raise ValueError(
                "No text could be extracted from document"
            )

        parents, child_chunks = build_hierarchical_chunks(
            extracted_text
        )

    if not parents or not child_chunks:
        raise ValueError(
            "No hierarchical chunks generated from document"
        )

    chunks = [child.content for child in child_chunks]

    save_document_chunks(
        document_id,
        parents,
        child_chunks
    )

    from app.services.embedding_service import generate_embeddings

    embeddings = generate_embeddings(chunks)

    store_embeddings(
        document_id=document_id,
        chunks=chunks,
        embeddings=embeddings
    )

    postgres_count = count_document_chunks(document_id)
    qdrant_count = count_document_vectors(document_id)

    if postgres_count != len(chunks) or qdrant_count != len(chunks):
        raise RuntimeError(
            f"Ingestion consistency check failed. "
            f"Expected: {len(chunks)}, "
            f"PostgreSQL: {postgres_count}, "
            f"Qdrant: {qdrant_count}"
        )

    complete_job(job_id, document_id)

    print(
        f"Generated {len(chunks)} chunks for document {document_id}"
    )

    print(
        f"Received job: {job_id} | "
        f"Document: {document_id} | "
        f"Message: {message_id}"
    )

async def process_message(message_id: str, data: dict) -> None:
    document_id = data.get("document_id")

    if not document_id:
        raise ValueError("Missing document_id in message")

    with document_lock(document_id):
        await _process_message(message_id, data)

def start_job_processing(job_id: str, document_id:str) -> bool:
    db = SessionLocal()

    try:
        job = db.query(IngestionJob).filter(
            IngestionJob.id == job_id,
            IngestionJob.document_id == document_id
        ).first()

        document = db.query(Document).filter(
            Document.id == document_id
        ).first()

        if not job or not document:
            return False

        if job.status == "completed":
            return False

        if document.status in ("completed", "deleting"):
            return False

        job.status = "processing"
        document.status = "processing"
        job.attempts +=1

        db.commit()
        return True

    except Exception:
        db.rollback()
        raise

    finally:
        db.close()


def get_document_details(document_id: str) -> dict:
    db = SessionLocal()

    try:
        document = db.query(Document).filter(
            Document.id == document_id
        ).first()

        if not document:
            raise ValueError(f"Document not found: {document_id}")

        return{
            "storage_path": document.storage_path,
            "content_type": document.content_type
        }

    finally:
        db.close()

def save_document_chunks(document_id: str, parents, child_chunks) -> None:
    db = SessionLocal()

    try:
        db.query(DocumentChunk).filter(
            DocumentChunk.document_id == document_id
        ).delete(synchronize_session=False)

        db.query(DocumentSection).filter(
            DocumentSection.document_id == document_id
        ).delete(synchronize_session=False)

        section_rows = []

        for parent in parents:
            section_rows.append(
                DocumentSection(
                    document_id=document_id,
                    section_index=parent.parent_index,
                    title=parent.title[:255],
                    content=parent.content
                )
            )

        db.add_all(section_rows)
        db.flush()

        # Map parser parent indexes to persisted database IDs.
        parent_ids = {
            section.section_index: section.id
            for section in section_rows
        }

        # Persist children with their parent references.
        for child in child_chunks:
            content_hash = hashlib.sha256(
                child.content.encode("utf-8")
            ).hexdigest()

            parent_id = parent_ids.get(child.parent_index)

            if parent_id is None:
                raise ValueError(
                    f"Missing parent section: {child.parent_index}"
                )

            db.add(
                DocumentChunk(
                    document_id=document_id,
                    chunk_index=child.chunk_index,
                    parent_id=parent_id,
                    content=child.content,
                    content_hash=content_hash
                )
            )

        db.commit()

    except Exception:
        db.rollback()
        raise

    finally:
        db.close()

def count_document_chunks(document_id: str) -> int:
    db = SessionLocal()

    try:
        return db.query(DocumentChunk).filter(
            DocumentChunk.document_id == document_id
        ).count()

    finally:
        db.close()


def complete_job(job_id: str, document_id: str) -> None:
    db = SessionLocal()

    try:
        job = db.query(IngestionJob).filter(
            IngestionJob.id == job_id,
            IngestionJob.document_id == document_id
        ).first()

        document = db.query(Document).filter(
            Document.id == document_id
        ).first()

        if not job or not document:
            raise ValueError("Job or document not found")

        if document.status == "deleting":
            raise ValueError("Cannot complete a document being deleted")
        job.status = "completed"
        document.status = "completed"

        db.commit()

    except Exception:
        db.rollback()
        raise

    finally:
        db.close()

def fail_job(job_id: str, document_id: str) -> None:
    with document_lock(document_id):
        db=SessionLocal()

        try:
            job = db.query(IngestionJob).filter(
                IngestionJob.id == job_id,
                IngestionJob.document_id == document_id
            ).first()

            document = db.query(Document).filter(
                Document.id == document_id
            ).first()

            if not job or not document:
                return

            if document.status == "deleting":
                return

            if document.status == "completed":
                job.status = "completed"
                db.commit()
                return

            if job.status == "completed":
                return

            job.status = "failed"
            document.status = "failed"

            db.commit()

        except Exception:
            db.rollback()
            raise

        finally:
            db.close()

def retry_job(job_id: str, document_id: str) -> None:
    with document_lock(document_id):
        db = SessionLocal()

        try:
            job = db.query(IngestionJob).filter(
                IngestionJob.id == job_id,
                IngestionJob.document_id == document_id
            ).first()

            document = db.query(Document).filter(
                Document.id == document_id
            ).first()

            if not job or not document:
                return

            if document.status == "deleting":
                return

            if document.status == "completed":
                job.status = "completed"
                db.commit()
                return

            if job.status == "completed":
                return

            job.status = "retrying"
            document.status = "retrying"


            db.commit()

        except Exception:
            db.rollback()
            raise

        finally:
            db.close()

def get_job_state(job_id: str, document_id: str) -> dict | None:
    db = SessionLocal()

    try:
        result = (
            db.query(IngestionJob, Document)
            .join(Document, IngestionJob.document_id == Document.id)
            .filter(
                IngestionJob.id == job_id,
                IngestionJob.document_id == document_id
            )
            .first()
        )

        if not result:
            return None

        job, document = result

        return {
            "attempts": job.attempts,
            "job_status": job.status,
            "document_status": document.status
        }

    finally:
        db.close()

async def handle_message(
        redis: Redis,
        stream: str,
        message_id: str,
        data: dict
) -> None:
    job_id = data.get("job_id")
    document_id = data.get("document_id")

    if not job_id or not document_id:
        print("Invalid payload. Leaving message pending.")
        return

    try:
        state = get_job_state(job_id, document_id)

        if state is None:
            print(f"Skipping stale Redis message: {message_id}")
            await redis.xack(
                stream,
                settings.REDIS_CONSUMER_GROUP,
                message_id
            )
            return

        if (
            state["job_status"] == "completed"
            or state["document_status"] in ("completed", "deleting")
        ):
            print(f"Skipping already completed or deleting document: {document_id}")
            await redis.xack(
                stream,
                settings.REDIS_CONSUMER_GROUP,
                message_id
            )
            return

        if state["attempts"] >= settings.MAX_JOB_ATTEMPTS:
            fail_job(job_id, document_id)

            await redis.xack(
                stream,
                settings.REDIS_CONSUMER_GROUP,
                message_id
            )

            print(f"Maximum attempts reached. Job failed: {job_id}")
            return

        await process_message(message_id, data)

        await redis.xack(
            stream,
            settings.REDIS_CONSUMER_GROUP,
            message_id
        )

        print(f"Acknowledged: {message_id}")

    except Exception as exc:
        print(f"Failed to process {message_id}: {exc}")

        try:
            state = get_job_state(job_id, document_id)

            if state is None:
                print(f"Job was deleted during processing: {job_id}")

                await redis.xack(
                    stream,
                    settings.REDIS_CONSUMER_GROUP,
                    message_id
                )
                return

            if (
                state["job_status"] == "completed"
                or state["document_status"] in ("completed", "deleting")
            ):

                await redis.xack(
                    stream,
                    settings.REDIS_CONSUMER_GROUP,
                    message_id
                )
                return

            if state["attempts"] >= settings.MAX_JOB_ATTEMPTS:
                fail_job(job_id, document_id)

                await redis.xack(
                    stream,
                    settings.REDIS_CONSUMER_GROUP,
                    message_id
                )

                print(f"Maximum attempts reached. Job failed: {job_id}")

            else:
                retry_job(job_id, document_id)
                print(f"Job will be retried. Attempt: {state['attempts']}")

        except Exception as db_error:
            print(f"Could not update job status: {db_error}")

async def recover_pending_messages(
        redis: Redis,
        min_idle_time_ms: int = 300000
        ) -> None:
    next_id = "0-0"

    while True:
        next_id, messages, deleted_ids = await redis.xautoclaim(
            name = settings.REDIS_STREAM_NAME,
            groupname = settings.REDIS_CONSUMER_GROUP,
            consumername = CONSUMER_NAME,
            min_idle_time = min_idle_time_ms,
            start_id = next_id,
            count = 10
        )

        for message_id, data in messages:
            print(f"Recovering pending message: {message_id}")

            await handle_message(
                redis,
                settings.REDIS_STREAM_NAME,
                message_id,
                data
            )

        if next_id == "0-0":
            break

async def run_worker():
    redis = get_redis()

    await redis.ping()

    print(f"Worker started: {CONSUMER_NAME}")

    await create_group_if_needed(redis)

    while True:

        await recover_pending_messages(redis)

        messages = await redis.xreadgroup(
            groupname = settings.REDIS_CONSUMER_GROUP,
            consumername = CONSUMER_NAME,
            streams = {settings.REDIS_STREAM_NAME: ">"},
            count=1,
            block=5000
        )

        for stream, entries in messages:
            for message_id, data in entries:
                await handle_message(
                    redis,
                    stream,
                    message_id,
                    data
                )

async def create_group_if_needed(redis: Redis):
    from redis.exceptions import ResponseError

    try:
        await redis.xgroup_create(
            name=settings.REDIS_STREAM_NAME,
            groupname=settings.REDIS_CONSUMER_GROUP,
            id="0",
            mkstream=True
        )
    except ResponseError as exc:
        if "BUSYGROUP" not in str(exc):
            raise

async def main():
    try:
        await run_worker()
    finally:
        await close_redis()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("Worker stopped.")
