"""Application configuration and environment management for ResearchPilot."""

from functools import lru_cache
from pathlib import Path
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    """Centralized settings loaded from environment variables and .env."""

    model_config = SettingsConfigDict(
        env_file=str(PROJECT_ROOT / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = Field(default="ResearchPilot API")
    app_version: str = Field(default="0.2.0")
    app_env: str = Field(default="development")
    log_level: str = Field(default="INFO")

    backend_host: str = Field(default="127.0.0.1")
    backend_port: int = Field(default=8000, ge=1, le=65535)
    frontend_origin: str = Field(default="http://localhost:5173")
    frontend_origins: str | None = Field(default=None)

    database_url: str = Field(default="sqlite:///./storage/db/researchpilot.db")
    upload_dir: str = Field(default="./storage/uploads")
    vector_store_dir: str = Field(default="./storage/vectors")
    chroma_collection_name: str = Field(default="researchpilot_papers")

    openalex_base_url: str = Field(default="https://api.openalex.org")
    openalex_email: str | None = Field(default=None)
    request_timeout_seconds: float = Field(default=15.0, gt=0)

    mcp_auto_connect: bool = Field(default=True)
    mcp_connect_timeout_seconds: float = Field(default=45.0, gt=0)
    mcp_python_executable: str | None = Field(default=None)
    mcp_research_search_module: str = Field(default="mcp_servers.research_search.src.server")
    mcp_document_processing_module: str = Field(default="mcp_servers.document_processing.src.server")
    mcp_citation_module: str = Field(default="mcp_servers.citation.src.server")

    gemini_api_key: str | None = Field(default=None)
    gemini_model: str = Field(default="gemini-3.5-flash-lite")
    gemini_embedding_model: str = Field(default="gemini-embedding-001")
    gemini_timeout_seconds: float = Field(default=60.0, gt=0)
    gemini_max_tool_rounds: int = Field(default=5, ge=1, le=20)
    embedding_batch_size: int = Field(default=10, ge=1, le=100)
    embedding_batch_delay_seconds: float = Field(default=0.25, ge=0.0, le=10.0)
    embedding_max_retries: int = Field(default=3, ge=0, le=10)
    embedding_retry_base_delay: float = Field(default=2.0, ge=0.0, le=30.0)
    embedding_max_retry_wait_seconds: float = Field(default=30.0, ge=0.0, le=120.0)

    max_upload_size_mb: int = Field(default=25, ge=1, le=200)
    chunk_size_chars: int = Field(default=1000, ge=200, le=8000)
    chunk_overlap_chars: int = Field(default=200, ge=0, le=2000)
    rag_top_k: int = Field(default=5, ge=1, le=20)

    @property
    def sqlite_db_path(self) -> Path:
        """Resolve a sqlite:/// URL or filesystem path to an absolute Path."""
        raw = self.database_url
        if raw.startswith("sqlite:///"):
            raw = raw[len("sqlite:///") :]
        path = Path(raw)
        if not path.is_absolute():
            path = (PROJECT_ROOT / path).resolve()
        return path

    @property
    def resolved_upload_dir(self) -> Path:
        """Resolve the designated PDF upload directory to an absolute Path."""
        path = Path(self.upload_dir)
        if not path.is_absolute():
            path = (PROJECT_ROOT / path).resolve()
        return path

    @property
    def resolved_vector_store_dir(self) -> Path:
        """Resolve the persistent ChromaDB directory to an absolute Path."""
        path = Path(self.vector_store_dir)
        if not path.is_absolute():
            path = (PROJECT_ROOT / path).resolve()
        return path

    @property
    def max_upload_bytes(self) -> int:
        """Maximum allowed upload size in bytes."""
        return self.max_upload_size_mb * 1024 * 1024

    @property
    def allowed_origins(self) -> list[str]:
        """Parse comma-separated CORS origins cleanly while keeping local dev defaults."""
        origins: list[str] = []
        raw_sources = [self.frontend_origin]
        if self.frontend_origins:
            raw_sources.extend(self.frontend_origins.split(","))
        if self.app_env.lower() == "development":
            raw_sources.extend(["http://localhost:5173", "http://127.0.0.1:5173"])
        for item in raw_sources:
            cleaned = item.strip().rstrip("/")
            if cleaned and cleaned not in origins:
                origins.append(cleaned)
        return origins


@lru_cache
def get_settings() -> Settings:
    """Return cached application settings."""
    return Settings()
