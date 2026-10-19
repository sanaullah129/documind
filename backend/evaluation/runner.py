import time
from dataclasses import dataclass, field
from functools import partial
from typing import Literal

from langchain_core.embeddings import Embeddings
from langchain_core.language_models import BaseChatModel
from langchain_qdrant import RetrievalMode, SparseEmbeddings
from qdrant_client import QdrantClient

from app.core.config import Settings
from app.rag.loaders import PageText
from app.rag.retrieval import (
    ANSWER_PROMPT,
    NO_ANSWER,
    Reranker,
    RetrievedChunk,
    format_context,
    retrieve_chunks,
)
from app.rag.splitter import split_pages
from app.rag.vectorstore import ensure_collection, get_vector_store, index_chunks
from evaluation.dataset import CorpusDoc, GoldenQuestion
from evaluation.judge import Metric, judge
from evaluation.metrics import first_hit_rank

EVAL_USER = "eval"
JUDGE_METRICS: tuple[Metric, ...] = ("faithfulness", "answer_relevancy", "correctness")


@dataclass(frozen=True)
class Mode:
    name: str
    search_mode: Literal["dense", "hybrid"]
    rerank: bool


ALL_MODES = {
    m.name: m
    for m in (
        Mode("dense", "dense", False),
        Mode("hybrid", "hybrid", False),
        Mode("hybrid+rerank", "hybrid", True),
    )
}


@dataclass(frozen=True)
class Components:
    embeddings: Embeddings
    sparse: SparseEmbeddings
    reranker: Reranker | None = None
    chat_model: BaseChatModel | None = None


@dataclass
class QuestionResult:
    question_id: str
    kind: str
    mode: str
    rank: int | None
    latency_ms: float
    retrieved: list[str]
    chunks: list[RetrievedChunk] = field(default_factory=list, repr=False)
    answer: str | None = None
    judge: dict[str, float | None] = field(default_factory=dict)


def build_index(corpus: list[CorpusDoc], comps: Components, settings: Settings) -> QdrantClient:
    qdrant = QdrantClient(location=":memory:")
    ensure_collection(qdrant, settings)
    # Index both vectors, exactly as ingestion does, so every mode searches the same data.
    store = get_vector_store(
        qdrant, comps.embeddings, comps.sparse, settings, mode=RetrievalMode.HYBRID
    )
    for doc in corpus:
        pages = [PageText(i, text) for i, text in enumerate(doc.pages, start=1)]
        chunks = split_pages(pages, settings.chunk_size, settings.chunk_overlap)
        index_chunks(
            store,
            qdrant,
            settings,
            user_id=EVAL_USER,
            document_id=doc.name,
            filename=doc.name,
            chunks=chunks,
        )
    return qdrant


def run_retrieval(
    qdrant: QdrantClient,
    comps: Components,
    settings: Settings,
    questions: list[GoldenQuestion],
    modes: list[Mode],
    k: int = 5,
) -> list[QuestionResult]:
    results: list[QuestionResult] = []
    for mode in modes:
        if mode.rerank and comps.reranker is None:
            raise ValueError(f"Mode {mode.name!r} needs a reranker")
        store = get_vector_store(
            qdrant,
            comps.embeddings,
            comps.sparse,
            settings,
            mode=RetrievalMode.DENSE if mode.search_mode == "dense" else RetrievalMode.HYBRID,
        )
        search = partial(
            retrieve_chunks,
            store,
            user_id=EVAL_USER,
            document_ids=[],
            k=k,
            reranker=comps.reranker if mode.rerank else None,
            candidates=settings.rerank_candidates,
        )

        if questions:
            search(questions[0].question)  # warm-up so one-off model start-up is not timed
        for q in questions:
            started = time.perf_counter()
            chunks = search(q.question)
            latency = (time.perf_counter() - started) * 1000
            results.append(
                QuestionResult(
                    question_id=q.id,
                    kind=q.kind,
                    mode=mode.name,
                    rank=first_hit_rank(chunks, q.doc, q.evidence),
                    latency_ms=latency,
                    retrieved=[f"{c.filename}:p{c.page}" for c in chunks],
                    chunks=chunks,
                )
            )
    return results


async def add_judgements(
    results: list[QuestionResult], questions: list[GoldenQuestion], chat_model: BaseChatModel
) -> None:
    """Generate an answer from each result's retrieved chunks and grade it with the judge."""
    by_id = {q.id: q for q in questions}
    for r in results:
        q = by_id[r.question_id]
        context = format_context(r.chunks)
        if r.chunks:
            reply = await (ANSWER_PROMPT | chat_model).ainvoke(
                {"context": context, "question": q.question, "history": []}
            )
            r.answer = str(reply.content)
        else:
            r.answer = NO_ANSWER
        r.judge = {
            "faithfulness": await judge(
                chat_model, "faithfulness", context=context, answer=r.answer
            ),
            "answer_relevancy": await judge(
                chat_model, "answer_relevancy", question=q.question, answer=r.answer
            ),
            "correctness": await judge(
                chat_model,
                "correctness",
                question=q.question,
                reference=q.reference,
                answer=r.answer,
            ),
        }
