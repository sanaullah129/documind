import pytest
from pydantic import ValidationError

from app.core.config import Settings
from app.core.errors import AppError


def make(**kwargs: object) -> Settings:
    return Settings(_env_file=None, **kwargs)  # type: ignore[arg-type]


def test_short_jwt_secret_rejected() -> None:
    with pytest.raises(ValidationError, match="at least 32"):
        make(jwt_secret="short")


def test_production_rejects_dev_default_secret() -> None:
    with pytest.raises(ValidationError, match="development default"):
        make(app_env="production", cookie_secure=True)


def test_production_requires_secure_cookie() -> None:
    with pytest.raises(ValidationError, match="COOKIE_SECURE"):
        make(app_env="production", jwt_secret="p" * 48, cookie_secure=False)


def test_chunk_overlap_must_be_smaller_than_chunk_size() -> None:
    with pytest.raises(ValidationError, match="CHUNK_OVERLAP"):
        make(chunk_size=100, chunk_overlap=100)


def test_rerank_candidates_must_cover_top_k() -> None:
    with pytest.raises(ValidationError, match="RERANK_CANDIDATES"):
        make(retrieval_top_k=10, rerank_candidates=5)


def test_production_valid() -> None:
    s = make(app_env="production", jwt_secret="p" * 48, cookie_secure=True)
    assert s.app_env == "production"


def test_app_error_carries_status_and_code() -> None:
    err = AppError(418, "teapot", "I am a teapot")
    assert (err.status_code, err.code, err.message) == (418, "teapot", "I am a teapot")
