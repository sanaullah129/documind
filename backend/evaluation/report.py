from collections import defaultdict
from datetime import UTC, datetime
from typing import Any

from evaluation.metrics import summarise
from evaluation.runner import JUDGE_METRICS, QuestionResult

HIT_TARGET = 0.85  # PRD success metric: hit rate@5


def _mean(values: list[float]) -> float | None:
    return sum(values) / len(values) if values else None


def summarise_mode(results: list[QuestionResult]) -> dict[str, Any]:
    summary: dict[str, Any] = summarise([r.rank for r in results])
    summary["n"] = len(results)
    summary["avg_latency_ms"] = _mean([r.latency_ms for r in results]) or 0.0

    by_kind: dict[str, list[QuestionResult]] = defaultdict(list)
    for r in results:
        by_kind[r.kind].append(r)
    summary["by_kind"] = {
        kind: {**summarise([r.rank for r in rs]), "n": len(rs)}
        for kind, rs in sorted(by_kind.items())
    }

    judged = {
        metric: _mean([s for r in results if (s := r.judge.get(metric)) is not None])
        for metric in JUDGE_METRICS
    }
    if any(v is not None for v in judged.values()):
        summary["judge"] = judged
    summary["missed"] = [r.question_id for r in results if r.rank is None]
    return summary


def build_report(
    results: list[QuestionResult], meta: dict[str, Any], mode_order: list[str]
) -> dict[str, Any]:
    modes = {name: summarise_mode([r for r in results if r.mode == name]) for name in mode_order}
    hybrid, dense = modes.get("hybrid"), modes.get("dense")
    return {
        "meta": {**meta, "generated_at": datetime.now(UTC).isoformat(timespec="seconds")},
        "modes": modes,
        "targets": {
            "hit@5_target": HIT_TARGET,
            "hit@5_pass": {name: m["hit@5"] >= HIT_TARGET for name, m in modes.items()},
            "hybrid_mrr_beats_dense": (hybrid["mrr"] > dense["mrr"] if hybrid and dense else None),
        },
        "questions": [
            {
                "id": r.question_id,
                "kind": r.kind,
                "mode": r.mode,
                "rank": r.rank,
                "latency_ms": round(r.latency_ms, 1),
                "retrieved": r.retrieved,
                **({"answer": r.answer, "judge": r.judge} if r.answer is not None else {}),
            }
            for r in results
        ],
    }


def _pct(value: float) -> str:
    return f"{value * 100:.0f}%"


def render_markdown(report: dict[str, Any]) -> str:
    meta, modes, targets = report["meta"], report["modes"], report["targets"]
    lines = [
        "# DocuMind evaluation report",
        "",
        f"Generated {meta['generated_at']}.",
        "",
        "## Setup",
        "",
        *[f"- {k}: {v}" for k, v in meta.items() if k != "generated_at"],
        "",
        "## Retrieval quality",
        "",
        "| Mode | hit@1 | hit@3 | hit@5 | MRR | avg latency (ms) |",
        "| --- | --- | --- | --- | --- | --- |",
        *[
            f"| {name} | {_pct(m['hit@1'])} | {_pct(m['hit@3'])} | {_pct(m['hit@5'])} "
            f"| {m['mrr']:.3f} | {m['avg_latency_ms']:.1f} |"
            for name, m in modes.items()
        ],
        "",
        "### By question type",
        "",
        "| Mode | Type | n | hit@5 | MRR |",
        "| --- | --- | --- | --- | --- |",
        *[
            f"| {name} | {kind} | {k['n']} | {_pct(k['hit@5'])} | {k['mrr']:.3f} |"
            for name, m in modes.items()
            for kind, k in m["by_kind"].items()
        ],
        "",
    ]

    if any("judge" in m for m in modes.values()):
        lines += [
            "## Answer quality (LLM judge, 0-1)",
            "",
            "| Mode | faithfulness | answer relevancy | correctness |",
            "| --- | --- | --- | --- |",
        ]
        for name, m in modes.items():
            j = m.get("judge", {})
            cells = [f"{j[x]:.2f}" if j.get(x) is not None else "n/a" for x in JUDGE_METRICS]
            lines.append(f"| {name} | " + " | ".join(cells) + " |")
        lines.append("")

    lines += ["## Success targets", ""]
    for name, passed in targets["hit@5_pass"].items():
        lines.append(
            f"- hit@5 >= {_pct(targets['hit@5_target'])} ({name}): {'PASS' if passed else 'FAIL'}"
        )
    beats = targets["hybrid_mrr_beats_dense"]
    if beats is not None:
        lines.append(f"- hybrid MRR beats dense MRR: {'PASS' if beats else 'FAIL'}")

    missed = {name: m["missed"] for name, m in modes.items() if m["missed"]}
    if missed:
        lines += ["", "## Questions with no hit in the top 5", ""]
        lines += [f"- {name}: {', '.join(ids)}" for name, ids in missed.items()]
    return "\n".join(lines) + "\n"
