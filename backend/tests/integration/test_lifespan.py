import pytest
from fastapi import FastAPI
from pydantic import SecretStr

from app.core.config import Settings
from app.main import create_app
from app.models import Document, DocumentStatus
from tests.fakes import FakeReranker, FakeSparse


@pytest.fixture(autouse=True)
def _offline_sparse(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("app.main.build_sparse_embeddings", lambda _settings: FakeSparse())


def lifespan_settings(
    settings: Settings, mongo_uri: str, db_name: str, **extra: object
) -> Settings:
    return settings.model_copy(
        update={
            "mongodb_uri": mongo_uri,
            "mongodb_db": db_name,
            "qdrant_url": ":memory:",
            **extra,
        }
    )


async def test_startup_marks_unfinished_documents_failed(
    settings: Settings, mongo_uri: str, db_name: str
) -> None:
    from beanie import PydanticObjectId

    for name, status in [
        ("pending", DocumentStatus.PENDING),
        ("processing", DocumentStatus.PROCESSING),
        ("ready", DocumentStatus.READY),
    ]:
        await Document(
            user_id=PydanticObjectId(),
            filename=name,
            size_bytes=1,
            storage_path="x",
            status=status,
        ).insert()

    app = create_app(lifespan_settings(settings, mongo_uri, db_name))
    async with app.router.lifespan_context(app):
        by_name = {d.filename: d async for d in Document.find_all()}

    assert by_name["pending"].status == DocumentStatus.FAILED
    assert by_name["processing"].status == DocumentStatus.FAILED
    assert "restart" in (by_name["processing"].error or "")
    assert by_name["ready"].status == DocumentStatus.READY


async def test_startup_without_azure_leaves_embeddings_unset(
    settings: Settings, mongo_uri: str, db_name: str
) -> None:
    app = create_app(lifespan_settings(settings, mongo_uri, db_name))
    async with app.router.lifespan_context(app):
        assert app.state.embeddings is None
        assert isinstance(app.state.sparse, FakeSparse)
        assert app.state.qdrant.collection_exists(settings.qdrant_collection)


async def test_reranker_is_built_only_when_enabled(
    settings: Settings, mongo_uri: str, db_name: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    built = FakeReranker("x")
    monkeypatch.setattr("app.main.build_reranker", lambda _settings: built)

    off = create_app(lifespan_settings(settings, mongo_uri, db_name))
    async with off.router.lifespan_context(off):
        assert off.state.reranker is None

    on = create_app(lifespan_settings(settings, mongo_uri, db_name, rerank_enabled=True))
    async with on.router.lifespan_context(on):
        assert on.state.reranker is built


async def test_startup_with_azure_builds_embeddings(
    settings: Settings, mongo_uri: str, db_name: str
) -> None:
    app: FastAPI = create_app(
        lifespan_settings(
            settings,
            mongo_uri,
            db_name,
            azure_openai_endpoint="https://x.openai.azure.com",
            azure_openai_api_key=SecretStr("key"),
            azure_openai_chat_deployment="chat",
            azure_openai_embedding_deployment="embed",
        )
    )
    async with app.router.lifespan_context(app):
        assert app.state.embeddings is not None
        assert app.state.chat_model is not None
