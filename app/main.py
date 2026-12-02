from fastapi import FastAPI

from app.core.config import settings
from app.db.database import Base, engine

from app.api.upload import router as upload_router
from app.api.jobs import router as jobs_router
from app.models.document import Document, IngestionJob

Base.metadata.create_all(bind=engine)

app = FastAPI(title=settings.APP_NAME)

app.include_router(upload_router, prefix="/api")
app.include_router(jobs_router, prefix="/api")

@app.get("/health")
def health():
    return {"status": "healthy"}
