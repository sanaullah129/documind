import pytest
from langchain_core.embeddings import DeterministicFakeEmbedding
from langchain_qdrant import RetrievalMode
from pydantic import SecretStr
from qdrant_client import QdrantClient

from app.core.config import Settings
from app.rag.embeddings import build_embeddings
from app.rag.retrieval import retrieve_chunks
from app.rag.sparse import build_sparse_embeddings
from app.rag.splitter import Chunk
from app.rag.vectorstore import (
    DENSE_VECTOR,
    SPARSE_VECTOR,
    chunk_point_id,
    count_document_vectors,
    create_qdrant_client,
    delete_document_vectors,
    ensure_collection,
    get_vector_store,
    index_chunks,
    search_mode,
)
from tests.fakes import FakeSparse

DIMS = 32


@pytest.fixture
def qdrant() -> QdrantClient:
    return QdrantClient(location=":memory:")


@pytest.fixture
def cfg() -> Settings:
    return Settings(_env_file=None, embedding_dimensions=DIMS, qdrant_collection="t_chunks")


def test_chunk_point_id_is_deterministic_and_unique() -> None:
    assert chunk_point_id("doc", 0) == chunk_point_id("doc", 0)
    assert chunk_point_id("doc", 0) != chunk_point_id("doc", 1)
    assert chunk_point_id("doc", 0) != chunk_point_id("other", 0)


def test_ensure_collection_declares_dense_and_sparse_and_is_idempotent(
    qdrant: QdrantClient, cfg: Settings
) -> None:
    ensure_collection(qdrant, cfg)
    ensure_collection(qdrant, cfg)
    info = qdrant.get_collection(cfg.qdrant_collection)
    vectors = info.config.params.vectors
    assert isinstance(vectors, dict)
    assert vectors[DENSE_VECTOR].size == DIMS
    assert info.config.params.sparse_vectors is not None
    assert SPARSE_VECTOR in info.config.params.sparse_vectors


def test_index_is_idempotent_and_delete_is_scoped(qdrant: QdrantClient, cfg: Settings) -> None:
    ensure_collection(qdrant, cfg)
    store = get_vector_store(
        qdrant,
        DeterministicFakeEmbedding(size=DIMS),
        FakeSparse(),
        cfg,
        mode=RetrievalMode.HYBRID,
    )
    chunks = [Chunk(1, 0, "hello"), Chunk(1, 1, "world")]

    for _ in range(2):
        index_chunks(
            store, qdrant, cfg, user_id="u1", document_id="d1", filename="a.pdf", chunks=chunks
        )
    index_chunks(
        store, qdrant, cfg, user_id="u1", document_id="d2", filename="b.pdf", chunks=chunks[:1]
    )

    assert count_document_vectors(qdrant, cfg, "d1") == 2
    assert count_document_vectors(qdrant, cfg, "d2") == 1

    points, _ = qdrant.scroll(cfg.qdrant_collection, limit=10, with_payload=True)
    payload = next(p.payload for p in points if p.payload and p.payload["page_content"] == "hello")
    assert payload is not None
    assert payload["metadata"]["user_id"] == "u1"
    assert payload["metadata"]["filename"] in {"a.pdf", "b.pdf"}

    delete_document_vectors(qdrant, cfg, "d1")
    assert count_document_vectors(qdrant, cfg, "d1") == 0
    assert count_document_vectors(qdrant, cfg, "d2") == 1


def test_create_qdrant_client_server_mode_is_lazy() -> None:
    client = create_qdrant_client(Settings(_env_file=None, qdrant_url="http://localhost:6333"))
    client.close()


def test_create_qdrant_client_memory_mode() -> None:
    client = create_qdrant_client(Settings(_env_file=None, qdrant_url=":memory:"))
    assert client.get_collections().collections == []


def test_build_embeddings_requires_configuration() -> None:
    with pytest.raises(ValueError, match="not configured"):
        build_embeddings(Settings(_env_file=None))


def test_build_embeddings_uses_deployment() -> None:
    cfg = Settings(
        _env_file=None,
        azure_openai_endpoint="https://x.openai.azure.com",
        azure_openai_api_key=SecretStr("key"),
        azure_openai_chat_deployment="chat",
        azure_openai_embedding_deployment="embed-dep",
    )
    emb = build_embeddings(cfg)
    assert emb.deployment == "embed-dep"
    assert emb.dimensions == 1536


def _indexed_store(qdrant: QdrantClient, cfg: Settings) -> None:
    ensure_collection(qdrant, cfg)
    store = get_vector_store(
        qdrant, DeterministicFakeEmbedding(size=DIMS), FakeSparse(), cfg, mode=RetrievalMode.HYBRID
    )
    chunks = [
        Chunk(1, 0, "apple orchard harvest season"),
        Chunk(1, 1, "zebra stripes camouflage pattern"),
        Chunk(1, 2, "ocean tides moon gravity"),
        Chunk(1, 3, "mountain glacier alpine climbing"),
    ]
    index_chunks(store, qdrant, cfg, user_id="u1", document_id="d1", filename="a", chunks=chunks)
    index_chunks(
        store, qdrant, cfg, user_id="u2", document_id="d2", filename="b", chunks=chunks[1:2]
    )


def test_hybrid_search_ranks_keyword_match_first(qdrant: QdrantClient, cfg: Settings) -> None:
    # The fake dense vectors are random, so only the sparse side can find the keyword.
    _indexed_store(qdrant, cfg)
    store = get_vector_store(
        qdrant, DeterministicFakeEmbedding(size=DIMS), FakeSparse(), cfg, mode=RetrievalMode.HYBRID
    )
    hits = retrieve_chunks(store, "zebra", user_id="u1", document_ids=[], k=3)
    assert hits[0].text.startswith("zebra stripes")


def test_hybrid_search_respects_user_and_document_filters(
    qdrant: QdrantClient, cfg: Settings
) -> None:
    _indexed_store(qdrant, cfg)
    store = get_vector_store(
        qdrant, DeterministicFakeEmbedding(size=DIMS), FakeSparse(), cfg, mode=RetrievalMode.HYBRID
    )
    for user, docs, allowed in [("u1", [], {"d1"}), ("u2", [], {"d2"}), ("u1", ["d2"], set())]:
        hits = retrieve_chunks(store, "zebra", user_id=user, document_ids=docs, k=10)
        assert {h.document_id for h in hits} <= allowed


def test_dense_mode_works_on_a_hybrid_indexed_collection(
    qdrant: QdrantClient, cfg: Settings
) -> None:
    _indexed_store(qdrant, cfg)
    store = get_vector_store(
        qdrant, DeterministicFakeEmbedding(size=DIMS), FakeSparse(), cfg, mode=RetrievalMode.DENSE
    )
    hits = retrieve_chunks(
        store, "zebra stripes camouflage pattern", user_id="u1", document_ids=[], k=2
    )
    assert len(hits) == 2
    # Identical text gives an identical fake embedding, so dense search finds it exactly.
    assert hits[0].text.startswith("zebra stripes")


def test_search_mode_follows_settings() -> None:
    assert search_mode(Settings(_env_file=None)) == RetrievalMode.HYBRID
    assert search_mode(Settings(_env_file=None, search_mode="dense")) == RetrievalMode.DENSE


def test_real_bm25_sparse_model_produces_vectors() -> None:
    try:
        sparse = build_sparse_embeddings(Settings(_env_file=None))
    except Exception as exc:  # model download needs network access
        pytest.skip(f"BM25 model unavailable: {exc}")
    vec = sparse.embed_query("quarterly revenue growth")
    assert len(vec.indices) == len(vec.values) > 0
    docs = sparse.embed_documents(["revenue grew", "revenue grew"])
    assert docs[0] == docs[1]
