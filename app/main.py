from fastapi import FastAPI

from app.core.config import settings
from app.db.database import Base, engine

from app.api.upload import router as upload_router
from app.api.jobs import router as jobs_router
from app.api.search import router as search_router
from app.api.ask import router as ask_router

from app.models.document import (
    Document,
    IngestionJob,
    DocumentChunk,
    DocumentSection
)

Base.metadata.create_all(bind=engine)

app = FastAPI(title=settings.APP_NAME)

app.include_router(upload_router, prefix="/api")
app.include_router(jobs_router, prefix="/api")
app.include_router(search_router, prefix="/api")
app.include_router(ask_router, prefix="/api")

@app.get("/health")
def health():
    return {"status": "healthy"}
