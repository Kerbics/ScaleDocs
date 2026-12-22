import os
import uuid
import hashlib

import redis

from fastapi import APIRouter, UploadFile, File, HTTPException, Depends
from sqlalchemy.orm import Session

from app.core.config import settings
from app.db.database import get_db
from app.models.document import Document, IngestionJob
from app.services.deletion_service import delete_document

import traceback

router = APIRouter(tags=["Documents"])

redis_client = redis.Redis.from_url(
    settings.REDIS_URL,
    decode_responses=True
)

@router.get("/upload/health")
def upload_health():
    return{"status": "upload router ready"}

@router.post("/documents")
def upload_document(
    file: UploadFile = File(...),
    db: Session = Depends(get_db)
):
    allowed_types = {
        "application/pdf",
        "text/plain",
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        "application/vnd.ms-excel",
        "text/html",
        "application/xhtml+xml",
    }

    if file.content_type not in allowed_types:
        raise HTTPException(
            status_code=400,
            detail="Unsupported file type"
        )

    content = file.file.read()

    max_size = settings.MAX_UPLOAD_SIZE_MB * 1024 * 1024

    if len(content) > max_size:
        raise HTTPException(
            status_code=413,
            detail="File too large"
        )

    if not content:
        raise HTTPException(
            status_code=400,
            detail="Empty file"
        )

    file_hash = hashlib.sha256(content).hexdigest()

    existing = db.query(Document).filter(
        Document.sha256 == file_hash
    ).first()

    if existing:
        raise HTTPException(
            status_code=409,
            detail="Document already exists"
        )

    document_id = str(uuid.uuid4())
    job_id = str(uuid.uuid4())

    os.makedirs(settings.UPLOAD_DIR, exist_ok=True)

    storage_path = os.path.join(
        settings.UPLOAD_DIR,
        f"{document_id}_{file.filename}"
    )

    with open(storage_path, "wb") as f:
        f.write(content)

    document = Document(
        id=document_id,
        filename=file.filename,
        content_type=file.content_type,
        storage_path=storage_path,
        sha256=file_hash,
        status="queued"
    )

    job = IngestionJob(
        id=job_id,
        document_id=document_id,
        status="queued",
        attempts=0
    )

    try:
        db.add(document)
        db.add(job)
        db.commit()

        redis_client.xadd(
            settings.REDIS_STREAM_NAME,
            {
                "job_id": job_id,
                "document_id": document_id
            }
        )

    except Exception as e:
        db.rollback()
        traceback.print_exc()

        if os.path.exists(storage_path):
            os.remove(storage_path)

        raise HTTPException(
            status_code=500,
            detail=str(e)
        )

    return {
        "message": "Document uploaded successfully",
        "document_id": document_id,
        "job_id": job_id,
        "status": "queued"
    }

@router.delete("/documents/{document_id}")
def delete_document_endpoint(document_id: str):

    try:
        deleted = delete_document(document_id)

        if not deleted:
            raise HTTPException(
                status_code=404,
                detail="Document not found"
            )

        return {
            "message": "Document deleted successfully",
            "document_id": document_id
        }

    except HTTPException:
        raise

    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail=f"Document deletion failed: {str(exc)}"
        )