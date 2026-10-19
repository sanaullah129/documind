from typing import Any

import pytest
from pydantic import ValidationError

from app.core.config import Settings, get_settings


def make(**kwargs: Any) -> Settings:
    return Settings(_env_file=None, **kwargs)


def test_defaults() -> None:
    s = make()
    assert s.embedding_dimensions == 1536
    assert s.cors_origins == ["http://localhost:3000"]
    assert s.azure_configured is False


def test_azure_configured_requires_all_fields() -> None:
    partial = make(azure_openai_endpoint="https://x.openai.azure.com", azure_openai_api_key="k")
    assert partial.azure_configured is False

    full = make(
        azure_openai_endpoint="https://x.openai.azure.com",
        azure_openai_api_key="k",
        azure_openai_chat_deployment="chat",
        azure_openai_embedding_deployment="embed",
    )
    assert full.azure_configured is True


def test_api_key_is_secret() -> None:
    s = make(azure_openai_api_key="super-secret")
    assert "super-secret" not in repr(s)


def test_env_vars_are_read(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("QDRANT_URL", "http://qdrant:6333")
    monkeypatch.setenv("CORS_ORIGINS", '["http://a.test","http://b.test"]')
    s = make()
    assert s.qdrant_url == "http://qdrant:6333"
    assert s.cors_origins == ["http://a.test", "http://b.test"]


def test_invalid_values_rejected() -> None:
    with pytest.raises(ValidationError):
        make(embedding_dimensions=0)
    with pytest.raises(ValidationError):
        make(app_env="staging")


def test_get_settings_is_cached() -> None:
    get_settings.cache_clear()
    assert get_settings() is get_settings()
    get_settings.cache_clear()
