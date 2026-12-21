from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

class Settings(BaseSettings):
    APP_NAME: str = "ScaleDocs"

    DATABASE_URL: str
    REDIS_URL: str

    UPLOAD_DIR: str = "uploads"
    MAX_UPLOAD_SIZE_MB: int = 20

    # REDIS configuration
    REDIS_STREAM_NAME: str = "scaledocs:ingestion"
    REDIS_CONSUMER_GROUP: str = "scaledocs-workers"

    # QDRANT configuration
    QDRANT_URL: str = "http://localhost:6333"
    QDRANT_COLLECTION: str = "scaledocs_documents"

    # LLM configuration
    LLM_PROVIDER: str = "ollama"
    LLM_MODEL: str = "qwen3:4b"
    OLLAMA_BASE_URL: str = "http://localhost:11434"
    LLM_TIMEOUT_SECONDS: int = 120
    LLM_TEMPERATURE: float = 0.2

    MAX_JOB_ATTEMPTS: int = 3

    # OCR configuration
    OCR_ENABLED: bool = True
    OCR_DPI: int = 150
    OCR_MIN_TEXT_LENGTH: int = 30
    OCR_LANGUAGE: str = "eng"
    TESSERACT_CMD: str | None = None
    TESSDATA_PREFIX: str | None = None

    model_config = SettingsConfigDict(
        env_file = ".env",
        env_file_encoding = "utf-8",
        extra = "ignore"
    )

    @field_validator("OCR_DPI")
    @classmethod
    def validate_ocr_dpi(cls, value: int) -> int:
        if not 72 <= value <= 300:
            raise ValueError("OCR_DPI must be between 72 and 300")
        return value

    @field_validator("OCR_MIN_TEXT_LENGTH")
    @classmethod
    def validate_ocr_min_text_length(cls, value: int) -> int:
        if value < 0:
            raise ValueError("OCR_MIN_TEXT_LENGTH cannot be negative")
        return value

settings = Settings()
