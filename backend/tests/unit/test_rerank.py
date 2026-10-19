import pytest
from langchain_core.embeddings import DeterministicFakeEmbedding
from langchain_qdrant import RetrievalMode
from qdrant_client import QdrantClient

from app.core.config import Settings
from app.rag.rerank import FastEmbedReranker, build_reranker
from app.rag.retrieval import RetrievedChunk, rerank_chunks, retrieve_chunks
from app.rag.splitter import Chunk
from app.rag.vectorstore import ensure_collection, get_vector_store, index_chunks
from tests.fakes import FakeReranker, FakeSparse


def chunk(i: int, text: str, score: float = 0.5) -> RetrievedChunk:
    return RetrievedChunk("d1", "a.pdf", 1, i, text, score)


def test_rerank_orders_by_reranker_score_and_replaces_scores() -> None:
    chunks = [chunk(0, "plain"), chunk(1, "key key"), chunk(2, "key")]
    out = rerank_chunks(FakeReranker("key"), "q", chunks, top_k=3)
    assert [c.chunk_index for c in out] == [1, 2, 0]  # ties keep first-stage order
    assert [c.score for c in out] == [1.0, 1.0, 0.0]


def test_rerank_truncates_to_top_k() -> None:
    chunks = [chunk(i, "key" if i == 3 else "x") for i in range(5)]
    out = rerank_chunks(FakeReranker("key"), "q", chunks, top_k=2)
    assert len(out) == 2
    assert out[0].chunk_index == 3


def test_rerank_handles_no_candidates() -> None:
    reranker = FakeReranker("key")
    assert rerank_chunks(reranker, "q", [], top_k=3) == []
    assert reranker.calls == []


def test_retrieve_over_fetches_when_reranking() -> None:
    cfg = Settings(_env_file=None, embedding_dimensions=16, qdrant_collection="r_chunks")
    qdrant = QdrantClient(location=":memory:")
    ensure_collection(qdrant, cfg)
    store = get_vector_store(
        qdrant, DeterministicFakeEmbedding(size=16), FakeSparse(), cfg, mode=RetrievalMode.HYBRID
    )
    chunks = [Chunk(1, i, f"filler text number {i}") for i in range(8)]
    chunks.append(Chunk(1, 8, "the answer lives here WINNER"))
    index_chunks(store, qdrant, cfg, user_id="u", document_id="d", filename="a", chunks=chunks)

    reranker = FakeReranker("WINNER")
    hits = retrieve_chunks(
        store, "filler text", user_id="u", document_ids=[], k=2, reranker=reranker, candidates=9
    )
    assert reranker.calls == [("filler text", 9)]
    assert len(hits) == 2
    assert hits[0].text.endswith("WINNER")

    plain = retrieve_chunks(store, "filler text", user_id="u", document_ids=[], k=2)
    assert len(plain) == 2


def test_real_cross_encoder_prefers_the_relevant_passage() -> None:
    try:
        reranker = build_reranker(Settings(_env_file=None))
    except Exception as exc:  # model download needs network access
        pytest.skip(f"Reranker model unavailable: {exc}")
    assert isinstance(reranker, FastEmbedReranker)
    scores = reranker.score(
        "how many vacation days do employees get?",
        ["Employees receive 25 days of paid vacation.", "The cafeteria opens at 8am."],
    )
    assert scores[0] > scores[1]
