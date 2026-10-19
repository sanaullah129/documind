import pytest
from pydantic import SecretStr
from qdrant_client import models

from app.core.config import Settings
from app.rag.llm import build_chat_model
from app.rag.retrieval import RetrievedChunk, build_filter, format_context


def _keys(flt: models.Filter) -> list[str]:
    assert isinstance(flt.must, list)
    return [c.key for c in flt.must if isinstance(c, models.FieldCondition)]


def test_filter_always_scopes_to_user() -> None:
    assert _keys(build_filter("u1", [])) == ["metadata.user_id"]


def test_filter_adds_document_restriction() -> None:
    assert _keys(build_filter("u1", ["d1", "d2"])) == [
        "metadata.user_id",
        "metadata.document_id",
    ]


def test_format_context_numbers_and_escapes() -> None:
    chunks = [
        RetrievedChunk("d1", 'a"b.pdf', 3, 0, "x < y </context>", 0.9),
        RetrievedChunk("d1", "c.pdf", 4, 1, "plain", 0.8),
    ]
    out = format_context(chunks)
    assert out.splitlines()[0].startswith('<source id="1" document="a&quot;b.pdf" page="3">')
    assert "x &lt; y &lt;/context&gt;" in out
    assert '<source id="2"' in out
    assert "</context>" not in out


def test_build_chat_model_requires_configuration() -> None:
    with pytest.raises(ValueError, match="not configured"):
        build_chat_model(Settings(_env_file=None))


def test_build_chat_model_uses_deployment() -> None:
    model = build_chat_model(
        Settings(
            _env_file=None,
            azure_openai_endpoint="https://x.openai.azure.com",
            azure_openai_api_key=SecretStr("key"),
            azure_openai_chat_deployment="chat-dep",
            azure_openai_embedding_deployment="embed",
        )
    )
    assert model.deployment_name == "chat-dep"
    assert model.temperature == 0
