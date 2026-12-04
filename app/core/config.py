from pydantic_settings import BaseSettings, SettingsConfigDict

class Settings(BaseSettings):
    APP_NAME: str = "ScaleDocs"

    DATABASE_URL: str
    REDIS_URL: str

    UPLOAD_DIR: str = "uploads"
    MAX_UPLOAD_SIZE_MB: int = 20

    REDIS_STREAM_NAME: str = "scaledocs:ingestion"
    REDIS_CONSUMER_GROUP: str = "scaledocs-workers"

    QDRANT_URL: str = "https;//localhost:6333"
    QDRANT_COLLECTION: str = "scaledocs_documents"

    MAX_JOB_ATTEMPTS: int = 3

    model_config = SettingsConfigDict(
        env_file = ".env",
        env_file_encoding = "utf-8",
        extra = "ignore"
    )

settings = Settings()