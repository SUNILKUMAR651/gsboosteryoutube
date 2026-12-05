"""BoardVerse AI core configuration loaded from environment variables."""

from functools import lru_cache
from pathlib import Path
from typing import List
from pydantic_settings import BaseSettings, SettingsConfigDict


BASE_DIR = Path(__file__).resolve().parents[4]


class Settings(BaseSettings):
    """Application settings with environment-driven overrides."""

    model_config = SettingsConfigDict(
        env_file=str(BASE_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    APP_ENV: str = "development"
    APP_NAME: str = "BoardVerse AI"
    API_BASE_URL: str = "http://localhost:8000"
    WEB_BASE_URL: str = "http://localhost:3000"
    CORS_ORIGINS: str = "http://localhost:3000,http://127.0.0.1:3000"

    JWT_SECRET_KEY: str = "dev-boardverse-jwt-secret-change-in-production-64chars-minimum"
    JWT_ALGORITHM: str = "HS256"
    JWT_EXPIRE_MINUTES: int = 1440
    SIGNED_URL_SECRET: str = "dev-boardverse-signed-url-secret-change-in-production"
    SIGNED_URL_TTL_SECONDS: int = 300
    ALLOW_DEV_LOGIN_FIXTURES: bool = True

    FIREBASE_PROJECT_ID: str = ""
    FIREBASE_CREDENTIALS_JSON: str = ""

    DATABASE_URL: str = f"sqlite:///{(BASE_DIR / 'storage' / 'boardverse_dev.db').as_posix()}"
    REDIS_URL: str = "redis://localhost:6379/0"
    USE_CELERY: bool = False

    STORAGE_ROOT: str = str(BASE_DIR / "storage")
    MAX_UPLOAD_MB: int = 2048
    ALLOWED_VIDEO_EXTENSIONS: str = ".mp4,.mkv,.webm,.mov"

    YOUTUBE_API_KEY: str = ""

    GEMINI_API_KEY: str = ""
    GEMINI_VISION_MODEL: str = "gemini-2.5-flash"
    OPENAI_API_KEY: str = ""
    OPENAI_VISION_MODEL: str = "gpt-4o-mini"
    WHISPER_MODEL: str = "base"
    OCR_PRIMARY_PROVIDER: str = "auto"
    OCR_ENABLE_LOCAL_TESSERACT: bool = True
    OCR_ENABLE_RAPIDOCR: bool = True
    AI_MAX_COST_USD_PER_LECTURE: float = 2.50

    CHROMIUM_EXECUTABLE_PATH: str = ""
    PDF_RENDER_TIMEOUT_MS: int = 60000

    RAZORPAY_MODE: str = "test"
    RAZORPAY_KEY_ID: str = ""
    RAZORPAY_KEY_SECRET: str = ""
    RAZORPAY_WEBHOOK_SECRET: str = ""

    @property
    def cors_origins_list(self) -> List[str]:
        return [origin.strip() for origin in self.CORS_ORIGINS.split(",") if origin.strip()]

    @property
    def allowed_extensions_list(self) -> List[str]:
        return [ext.strip().lower() for ext in self.ALLOWED_VIDEO_EXTENSIONS.split(",") if ext.strip()]

    @property
    def storage_path(self) -> Path:
        p = Path(self.STORAGE_ROOT)
        p.mkdir(parents=True, exist_ok=True)
        return p


@lru_cache
def get_settings() -> Settings:
    return Settings()
