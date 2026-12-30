from dataclasses import dataclass, field
import os
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")
load_dotenv()


def _parse_origins(raw: str) -> list[str]:
    origins = [origin.strip() for origin in raw.split(",") if origin.strip()]
    return origins or ["http://localhost:5173", "http://127.0.0.1:5173"]


@dataclass(frozen=True)
class Settings:
    app_name: str = "DeepRead"
    app_version: str = "1.0.0"

    # LLM provider (OpenAI-compatible; default: Groq)
    llm_api_key: str = field(default_factory=lambda: os.getenv("LLM_API_KEY", ""))
    llm_base_url: str = field(
        default_factory=lambda: os.getenv("LLM_BASE_URL", "https://api.groq.com/openai/v1")
    )
    llm_model: str = field(
        default_factory=lambda: os.getenv("LLM_MODEL", "openai/gpt-oss-120b")
    )

    # Vector store & retrieval
    chroma_persist_dir: str = field(
        default_factory=lambda: os.getenv("CHROMA_PERSIST_DIR", "./chroma_db")
    )
    min_cosine_similarity: float = field(
        default_factory=lambda: float(os.getenv("MIN_COSINE_SIMILARITY", "0.22"))
    )

    # Limits & safety
    max_file_size_mb: int = field(
        default_factory=lambda: int(os.getenv("MAX_FILE_SIZE_MB", "10"))
    )
    max_pages_per_pdf: int = field(
        default_factory=lambda: int(os.getenv("MAX_PAGES_PER_PDF", "50"))
    )
    max_files_per_session: int = field(
        default_factory=lambda: int(os.getenv("MAX_FILES_PER_SESSION", "5"))
    )
    max_question_length: int = field(
        default_factory=lambda: int(os.getenv("MAX_QUESTION_LENGTH", "1000"))
    )
    upload_rate_limit: str = field(
        default_factory=lambda: os.getenv("UPLOAD_RATE_LIMIT", "10/minute")
    )
    chat_rate_limit: str = field(
        default_factory=lambda: os.getenv("CHAT_RATE_LIMIT", "20/minute")
    )

    # CORS
    allowed_origins: list[str] = field(
        default_factory=lambda: _parse_origins(
            os.getenv("ALLOWED_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173")
        )
    )


settings = Settings()
