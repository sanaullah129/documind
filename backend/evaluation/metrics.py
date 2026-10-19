from collections.abc import Sequence

from app.rag.retrieval import RetrievedChunk

KS = (1, 3, 5)


def _normalise(text: str) -> str:
    return " ".join(text.lower().split())


def first_hit_rank(chunks: Sequence[RetrievedChunk], doc: str, evidence: str) -> int | None:
    """1-based rank of the first chunk from `doc` that contains the evidence phrase."""
    needle = _normalise(evidence)
    for rank, chunk in enumerate(chunks, start=1):
        if chunk.filename == doc and needle in _normalise(chunk.text):
            return rank
    return None


def summarise(ranks: Sequence[int | None], ks: Sequence[int] = KS) -> dict[str, float]:
    """Hit rate at each k and mean reciprocal rank over a set of questions."""
    n = len(ranks)
    if n == 0:
        return {**{f"hit@{k}": 0.0 for k in ks}, "mrr": 0.0}
    out = {f"hit@{k}": sum(r is not None and r <= k for r in ranks) / n for k in ks}
    out["mrr"] = sum(1 / r for r in ranks if r is not None) / n
    return out
