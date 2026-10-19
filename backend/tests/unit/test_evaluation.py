import json
from pathlib import Path

import pytest
from langchain_core.embeddings import DeterministicFakeEmbedding

from app.core.config import Settings
from app.rag.loaders import PageText
from app.rag.retrieval import RetrievedChunk
from app.rag.splitter import split_pages
from evaluation.dataset import CorpusDoc, GoldenQuestion, load_corpus, load_golden
from evaluation.embeddings import LocalEmbeddings
from evaluation.judge import judge, parse_score
from evaluation.metrics import first_hit_rank, summarise
from evaluation.report import HIT_TARGET, build_report, render_markdown
from evaluation.runner import (
    ALL_MODES,
    Components,
    QuestionResult,
    add_judgements,
    build_index,
    run_retrieval,
)
from tests.fakes import FakeChatModel, FakeReranker, FakeSparse

DIMS = 16


def chunk(doc: str, text: str, page: int = 1) -> RetrievedChunk:
    return RetrievedChunk(doc, doc, page, 0, text, 1.0)


class TestDataset:
    def test_bundled_data_loads_and_is_consistent(self) -> None:
        corpus = load_corpus()
        golden = load_golden(corpus)
        assert len(corpus) >= 4
        assert len(golden) >= 15
        assert {q.kind for q in golden} == {"lexical", "paraphrase"}

    def test_every_evidence_phrase_survives_chunking(self) -> None:
        # Guards the golden set: if chunking splits the evidence, no mode could ever score a hit.
        corpus = {d.name: d for d in load_corpus()}
        for q in load_golden(list(corpus.values())):
            pages = [PageText(i, t) for i, t in enumerate(corpus[q.doc].pages, start=1)]
            chunks = split_pages(pages, 250, 50)
            ranked = [chunk(q.doc, c.text) for c in chunks]
            assert first_hit_rank(ranked, q.doc, q.evidence) is not None, q.id

    def test_rejects_unknown_documents(self, tmp_path: Path) -> None:
        path = tmp_path / "g.jsonl"
        row = {
            "id": "x",
            "kind": "lexical",
            "question": "q",
            "doc": "nope",
            "evidence": "e",
            "reference": "r",
        }
        path.write_text(json.dumps(row))
        with pytest.raises(ValueError, match="unknown documents"):
            load_golden([CorpusDoc("real", ["text"])], path)

    def test_rejects_duplicate_ids(self, tmp_path: Path) -> None:
        path = tmp_path / "g.jsonl"
        row = {
            "id": "x",
            "kind": "lexical",
            "question": "q",
            "doc": "real",
            "evidence": "e",
            "reference": "r",
        }
        path.write_text(json.dumps(row) + "\n\n" + json.dumps(row) + "\n")
        with pytest.raises(ValueError, match="unique"):
            load_golden([CorpusDoc("real", ["text"])], path)


class TestMetrics:
    def test_first_hit_requires_the_right_document_and_evidence(self) -> None:
        chunks = [
            chunk("other", "the answer is 42"),
            chunk("target", "unrelated text"),
            chunk("target", "The  Answer\nIs 42 days"),
        ]
        assert first_hit_rank(chunks, "target", "answer is 42") == 3
        assert first_hit_rank(chunks, "target", "never mentioned") is None
        assert first_hit_rank([], "target", "x") is None

    def test_summarise_hit_rates_and_mrr(self) -> None:
        out = summarise([1, 3, None, 5])
        assert out["hit@1"] == 0.25
        assert out["hit@3"] == 0.5
        assert out["hit@5"] == 0.75
        assert out["mrr"] == pytest.approx((1 + 1 / 3 + 0 + 1 / 5) / 4)

    def test_summarise_empty(self) -> None:
        assert summarise([]) == {"hit@1": 0.0, "hit@3": 0.0, "hit@5": 0.0, "mrr": 0.0}


class TestJudge:
    @pytest.mark.parametrize(
        ("raw", "expected"),
        [
            ('{"score": 0.8, "reason": "ok"}', 0.8),
            ('Sure! {"score": 1, "reason": "x"} done', 1.0),
            ('{"score": 7}', 1.0),
            ('{"score": -3}', 0.0),
            ('{"score": "high"}', None),
            ('{"reason": "no score"}', None),
            ("not json at all", None),
            ("{broken", None),
        ],
    )
    def test_parse_score(self, raw: str, expected: float | None) -> None:
        assert parse_score(raw) == expected

    async def test_judge_returns_the_models_score(self) -> None:
        model = FakeChatModel(tokens=['{"score": 0.6, "reason": "partly"}'])
        score = await judge(model, "faithfulness", context="c", answer="a")
        assert score == 0.6
        prompt = str(model.seen[0][1].content)
        assert "CONTEXT" in prompt
        assert "ANSWER" in prompt

    async def test_judge_swallows_model_errors(self) -> None:
        model = FakeChatModel(fail_generate=True)
        score = await judge(model, "correctness", question="q", reference="r", answer="a")
        assert score is None


def settings() -> Settings:
    return Settings(
        _env_file=None,
        embedding_dimensions=DIMS,
        qdrant_collection="eval_test",
        chunk_size=120,
        chunk_overlap=10,
        rerank_candidates=10,
    )


CORPUS = [
    CorpusDoc(
        "fruit", ["apples grow in orchards and ripen every autumn season", "pears are sweet"]
    ),
    CorpusDoc("zoo", ["zebra stripes act as camouflage on the savanna", "lions sleep all day"]),
]
QUESTIONS = [
    GoldenQuestion("q1", "lexical", "zebra", "zoo", "zebra stripes", "Camouflage."),
    GoldenQuestion("q2", "lexical", "orchards", "fruit", "apples grow", "Apples."),
]


def components(
    reranker: FakeReranker | None = None, chat: FakeChatModel | None = None
) -> Components:
    return Components(DeterministicFakeEmbedding(size=DIMS), FakeSparse(), reranker, chat)


class TestRunner:
    def test_hybrid_finds_keyword_questions_at_rank_one(self) -> None:
        comps = components()
        cfg = settings()
        qdrant = build_index(CORPUS, comps, cfg)
        results = run_retrieval(qdrant, comps, cfg, QUESTIONS, [ALL_MODES["hybrid"]])
        assert [r.rank for r in results] == [1, 1]
        assert results[0].retrieved[0] == "zoo:p1"
        assert results[0].latency_ms >= 0
        assert {r.mode for r in results} == {"hybrid"}

    def test_runs_every_requested_mode(self) -> None:
        comps = components(FakeReranker("zebra"))
        cfg = settings()
        results = run_retrieval(
            build_index(CORPUS, comps, cfg), comps, cfg, QUESTIONS, list(ALL_MODES.values())
        )
        assert {r.mode for r in results} == set(ALL_MODES)
        assert len(results) == len(QUESTIONS) * len(ALL_MODES)

    def test_rerank_mode_requires_a_reranker(self) -> None:
        comps = components()
        cfg = settings()
        with pytest.raises(ValueError, match="needs a reranker"):
            run_retrieval(
                build_index(CORPUS, comps, cfg), comps, cfg, QUESTIONS, [ALL_MODES["hybrid+rerank"]]
            )

    def test_no_questions_gives_no_results(self) -> None:
        comps = components()
        cfg = settings()
        assert (
            run_retrieval(build_index(CORPUS, comps, cfg), comps, cfg, [], [ALL_MODES["dense"]])
            == []
        )

    async def test_judging_adds_answers_and_scores(self) -> None:
        chat = FakeChatModel(tokens=['{"score": 0.5, "reason": "ok"}'])
        comps = components(chat=chat)
        cfg = settings()
        results = run_retrieval(
            build_index(CORPUS, comps, cfg), comps, cfg, QUESTIONS, [ALL_MODES["hybrid"]]
        )
        await add_judgements(results, QUESTIONS, chat)
        assert all(r.answer for r in results)
        assert results[0].judge == {
            "faithfulness": 0.5,
            "answer_relevancy": 0.5,
            "correctness": 0.5,
        }

    async def test_empty_retrieval_is_judged_as_no_answer(self) -> None:
        chat = FakeChatModel(tokens=['{"score": 0, "reason": "none"}'])
        result = QuestionResult("q1", "lexical", "dense", None, 1.0, [], chunks=[])
        await add_judgements([result], QUESTIONS, chat)
        assert result.answer is not None
        assert "couldn't find" in result.answer


def result(
    qid: str, kind: str, mode: str, rank: int | None, judged: float | None = None
) -> QuestionResult:
    r = QuestionResult(qid, kind, mode, rank, 10.0, ["a:p1"])
    if judged is not None:
        r.answer = "answer"
        r.judge = {"faithfulness": judged, "answer_relevancy": judged, "correctness": None}
    return r


class TestReport:
    def results(self, judged: float | None = None) -> list[QuestionResult]:
        return [
            result("q1", "lexical", "dense", 1, judged),
            result("q2", "paraphrase", "dense", None, judged),
            result("q1", "lexical", "hybrid", 1, judged),
            result("q2", "paraphrase", "hybrid", 2, judged),
        ]

    def test_summaries_targets_and_markdown(self) -> None:
        report = build_report(self.results(), {"questions": 2}, ["dense", "hybrid"])
        assert report["modes"]["dense"]["hit@5"] == 0.5
        assert report["modes"]["dense"]["missed"] == ["q2"]
        assert report["modes"]["hybrid"]["hit@5"] == 1.0
        assert report["modes"]["hybrid"]["by_kind"]["paraphrase"]["n"] == 1
        assert report["targets"]["hit@5_pass"] == {"dense": False, "hybrid": True}
        assert report["targets"]["hybrid_mrr_beats_dense"] is True
        assert "judge" not in report["modes"]["dense"]
        assert report["questions"][0]["id"] == "q1"
        assert "answer" not in report["questions"][0]

        md = render_markdown(report)
        assert "## Retrieval quality" in md
        assert "| hybrid | 50% | 100% | 100% |" in md
        assert f"hit@5 >= {HIT_TARGET * 100:.0f}% (dense): FAIL" in md
        assert "hybrid MRR beats dense MRR: PASS" in md
        assert "Questions with no hit in the top 5" in md
        assert "Answer quality" not in md
        json.dumps(report)  # must be serialisable

    def test_judge_scores_are_averaged_and_rendered(self) -> None:
        report = build_report(self.results(judged=0.5), {}, ["dense", "hybrid"])
        assert report["modes"]["dense"]["judge"] == {
            "faithfulness": 0.5,
            "answer_relevancy": 0.5,
            "correctness": None,
        }
        assert report["questions"][0]["answer"] == "answer"
        md = render_markdown(report)
        assert "## Answer quality" in md
        assert "| dense | 0.50 | 0.50 | n/a |" in md

    def test_comparison_is_skipped_without_both_modes(self) -> None:
        only = [r for r in self.results() if r.mode == "hybrid"]
        report = build_report(only, {}, ["hybrid"])
        assert report["targets"]["hybrid_mrr_beats_dense"] is None
        assert "beats dense" not in render_markdown(report)
        assert "Questions with no hit" not in render_markdown(report)


def test_local_embeddings_produce_fixed_size_vectors() -> None:
    try:
        emb = LocalEmbeddings()
    except Exception as exc:  # model download needs network access
        pytest.skip(f"Local embedding model unavailable: {exc}")
    assert emb.dimensions == 384
    assert len(emb.embed_query("hello")) == 384
    docs = emb.embed_documents(["a", "b"])
    assert len(docs) == 2
    assert all(isinstance(x, float) for x in docs[0])
