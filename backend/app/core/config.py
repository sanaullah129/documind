from functools import lru_cache
from typing import Literal, Self

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_name: str = "DocuMind API"
    app_env: Literal["local", "test", "production"] = "local"
    log_level: str = "INFO"
    cors_origins: list[str] = Field(default_factory=lambda: ["http://localhost:3000"])

    azure_openai_endpoint: str | None = None
    azure_openai_api_key: SecretStr | None = None
    azure_openai_api_version: str = "2024-10-21"
    azure_openai_chat_deployment: str | None = None
    azure_openai_embedding_deployment: str | None = None
    embedding_dimensions: int = Field(default=1536, gt=0)
    # Set to false for models with a fixed size, such as text-embedding-ada-002.
    azure_openai_send_dimensions: bool = True

    mongodb_uri: str = "mongodb://localhost:27017"
    mongodb_db: str = "documind"

    qdrant_url: str = "http://localhost:6333"
    qdrant_api_key: SecretStr | None = None  # needed for Qdrant Cloud
    qdrant_collection: str = "documind_chunks"

    jwt_secret: SecretStr = SecretStr("dev-only-secret-change-me-dev-only-secret")
    access_token_ttl_min: int = Field(default=15, gt=0)
    refresh_token_ttl_days: int = Field(default=7, gt=0)
    cookie_secure: bool = False

    upload_dir: str = "uploads"
    max_upload_mb: int = Field(default=20, gt=0)

    chunk_size: int = Field(default=1000, gt=0)
    chunk_overlap: int = Field(default=150, ge=0)
    retrieval_top_k: int = Field(default=5, gt=0)
    chat_history_turns: int = Field(default=3, ge=0)
    search_mode: Literal["hybrid", "dense"] = "hybrid"
    sparse_model: str = "Qdrant/bm25"
    rerank_enabled: bool = False
    reranker_model: str = "Xenova/ms-marco-MiniLM-L-6-v2"
    rerank_candidates: int = Field(default=20, gt=0)

    # LangGraph chat workflow. Each enabled step costs one extra model call per question.
    agent_grading: bool = True
    agent_max_rewrites: int = Field(default=1, ge=0, le=3)
    agent_verify: bool = True
    agent_followups: bool = True

    rate_limit_enabled: bool = True
    rate_limit_auth_per_minute: int = Field(default=10, gt=0)
    rate_limit_chat_per_minute: int = Field(default=20, gt=0)
    rate_limit_upload_per_minute: int = Field(default=10, gt=0)

    @model_validator(mode="after")
    def _check_secrets(self) -> Self:
        secret = self.jwt_secret.get_secret_value()
        if len(secret) < 32:
            raise ValueError("JWT_SECRET must be at least 32 characters")
        if self.chunk_overlap >= self.chunk_size:
            raise ValueError("CHUNK_OVERLAP must be smaller than CHUNK_SIZE")
        if self.rerank_candidates < self.retrieval_top_k:
            raise ValueError("RERANK_CANDIDATES must be at least RETRIEVAL_TOP_K")
        if self.app_env == "production":
            if "dev-only" in secret:
                raise ValueError("JWT_SECRET must not use the development default in production")
            if not self.cookie_secure:
                raise ValueError("COOKIE_SECURE must be true in production")
        return self

    @property
    def max_upload_bytes(self) -> int:
        return self.max_upload_mb * 1024 * 1024

    @property
    def azure_configured(self) -> bool:
        return all(
            (
                self.azure_openai_endpoint,
                self.azure_openai_api_key,
                self.azure_openai_chat_deployment,
                self.azure_openai_embedding_deployment,
            )
        )


@lru_cache
def get_settings() -> Settings:
    return Settings()
