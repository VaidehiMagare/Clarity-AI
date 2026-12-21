
from pathlib import Path
from typing import Literal

from pydantic import (
    Field,
    SecretStr,
    field_validator,
    model_validator,
)
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import URL


# Resolve the project root independently of the terminal directory.
BASE_DIR = Path(__file__).resolve().parents[2]


class DatabaseSettings(BaseSettings):
    """Common database configuration."""

    model_config = SettingsConfigDict(
        env_file=BASE_DIR / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
        hide_input_in_errors=True,
    )

    postgres_db: str
    db_host: str = "127.0.0.1"
    db_port: int = 5433


class AdminSettings(DatabaseSettings):
    """Credentials used for database administration and migrations."""

    postgres_user: str
    postgres_password: SecretStr

    @property
    def database_url(self) -> URL:
        return URL.create(
            drivername="postgresql+psycopg",
            username=self.postgres_user,
            password=self.postgres_password.get_secret_value(),
                        host=self.db_host,
            port=self.db_port,
            database=self.postgres_db,
        )


class JWTSettings(BaseSettings):
    """Configuration for JWT access-token authentication."""

    model_config = SettingsConfigDict(
        env_file=BASE_DIR / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
        hide_input_in_errors=True,
    )

    # Require a sufficiently long signing secret.
    jwt_secret_key: SecretStr = Field(min_length=64)

    # Access tokens expire after 30 minutes by default.
    jwt_access_token_expire_minutes: int = Field(
        default=30,
        gt=0,
    )


class AppSettings(DatabaseSettings):
    """Restricted credentials used by the FastAPI application."""

    app_db_user: Literal["ragapp"]
    app_db_password: SecretStr

    @property
    def database_url(self) -> URL:
        return URL.create(
            drivername="postgresql+psycopg",
                        username=self.app_db_user,
            password=self.app_db_password.get_secret_value(),
            host=self.db_host,
            port=self.db_port,
            database=self.postgres_db,
        )


class DocumentSettings(BaseSettings):
    """Configuration for PDF uploads and document storage."""

    model_config = SettingsConfigDict(
        env_file=BASE_DIR / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
        hide_input_in_errors=True,
    )

    # Maximum size of a single uploaded PDF.
    max_pdf_size_mb: int = Field(default=10, gt=0)

    # Maximum number of pages in one PDF.
    max_pdf_pages: int = Field(default=100, gt=0)

    # Maximum number of documents belonging to one user.
    max_documents_per_user: int = Field(default=20, gt=0)

    # Maximum cumulative storage per user.
    max_user_storage_mb: int = Field(default=100, gt=0)

    @property
    def max_pdf_size_bytes(self) -> int:
        """Convert the individual PDF limit into bytes."""

        return self.max_pdf_size_mb * 1024 * 1024

    @property
    def max_user_storage_bytes(self) -> int:
        """Convert the cumulative storage limit into bytes."""

        return self.max_user_storage_mb * 1024 * 1024

    @property
    def upload_directory(self) -> Path:
        """Return the local directory for uploaded documents."""

        return BASE_DIR / "uploads" / "documents"


class ChunkingSettings(BaseSettings):
    """Configuration for page-aware document chunking."""

    model_config = SettingsConfigDict(
        env_file=BASE_DIR / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
        hide_input_in_errors=True,
    )

    # Maximum number of words in each chunk.
    chunk_size_words: int = Field(
        default=150,
        gt=0,
    )
    # Number of words repeated between consecutive chunks.
    chunk_overlap_words: int = Field(
        default=30,
        ge=0,
    )


class EmbeddingSettings(BaseSettings):
    """Configuration for local embedding generation."""

    model_config = SettingsConfigDict(
        env_file=BASE_DIR / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
        hide_input_in_errors=True,
    )

    # Keep the selected embedding model consistent.
    embedding_model_name: Literal[
        "BAAI/bge-small-en-v1.5"
    ] = "BAAI/bge-small-en-v1.5"

    # Number of texts processed together during inference.
    embedding_batch_size: int = Field(
        default=16,
        ge=1,
        le=64,
    )

    @property
    def embedding_cache_directory(self) -> Path:
        """Reuse the downloaded local embedding model."""

        return BASE_DIR / ".fastembed_cache"

class LLMSettings(BaseSettings):
    """Configuration for Groq language model inference."""

    model_config = SettingsConfigDict(
        env_file=BASE_DIR / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
        hide_input_in_errors=True,
    )

    # Keep API credentials protected from normal representations.
    groq_api_key: SecretStr = Field(
        min_length=1,
    )

    # Language model used for answer generation.
    groq_model: str = Field(
        default="openai/gpt-oss-20b",
        min_length=1,
    )

    # Maximum request timeout in seconds.
    groq_timeout_seconds: float = Field(
        default=60,
        gt=0,
        le=180,
    )

    # Maximum generated tokens per completion.
    groq_max_completion_tokens: int = Field(
        default=2048,
        ge=1,
        le=8192,
    )

    @field_validator("groq_api_key")
    @classmethod
    def validate_api_key(cls, value: SecretStr) -> SecretStr:
        """Reject empty or whitespace-only API credentials."""

        key = value.get_secret_value()

        if not key.strip() or key != key.strip():
            raise ValueError(
                "Invalid Groq API key configuration."
            )

        return value

    @field_validator("groq_model")
    @classmethod
    def validate_model(cls, value: str) -> str:
        """Reject empty model names."""

        value = value.strip()

        if not value:
            raise ValueError(
                "Groq model name cannot be empty."
            )

        return value

class RAGSettings(BaseSettings):
    """Configuration for retrieval-augmented generation."""

    model_config = SettingsConfigDict(
        env_file=BASE_DIR / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
        hide_input_in_errors=True,
    )

    # Minimum best-match similarity before attempting generation.
    rag_min_similarity: float = Field(
        default=0.49,
        ge=0.0,
        le=1.0,
    )

    # Maximum candidate passages retrieved from PostgreSQL.
    rag_retrieval_limit: int = Field(
        default=10,
        ge=1,
        le=20,
    )

    # Maximum unique passages included in the LLM context.
    rag_max_context_chunks: int = Field(
        default=6,
        ge=1,
        le=20,
    )

    @model_validator(mode="after")
    def validate_context_limit(self):
        """Ensure context size does not exceed retrieval size."""

        if self.rag_max_context_chunks > self.rag_retrieval_limit:
            raise ValueError(
                "Context chunk limit cannot exceed retrieval limit."
            )

        return self



class RateLimitSettings(BaseSettings):
    """Configurable API request limits."""

    model_config = SettingsConfigDict(
        env_file=BASE_DIR / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
        hide_input_in_errors=True,
    )

    # Duration of the rolling request window.
    rate_limit_window_seconds: int = Field(
        default=60,
        ge=1,
        le=3600,
    )

    # Maximum registrations from one IP address.
    rate_limit_register: int = Field(
        default=5,
        ge=1,
        le=1000,
    )

    # Maximum login attempts from one IP address.
    rate_limit_login: int = Field(
        default=10,
        ge=1,
        le=1000,
    )

    # Maximum PDF uploads per authenticated user.
    rate_limit_upload: int = Field(
        default=10,
        ge=1,
        le=1000,
    )

    # Maximum semantic searches per user.
    rate_limit_search: int = Field(
        default=30,
        ge=1,
        le=1000,
    )

    # Shared quota for regular and streaming chat.
    rate_limit_chat: int = Field(
        default=15,
        ge=1,
        le=1000,
    )

    # Maximum number of active rate-limit identities.
    rate_limit_max_keys: int = Field(
        default=10000,
        ge=1,
        le=100000,
    )