from pydantic_settings import BaseSettings

class Settings(BaseSettings):
    APP_NAME: str = "ScaleDocs"

    DATABASE_URL: str
    REDIS_URL: str

    UPLOAD_DIR: str = "uploads"
    MAX_UPLOAD_SIZE_MB: int = 20

    class Config:
        env_file = ".env"

settings = Settings()