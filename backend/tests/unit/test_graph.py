import pytest

from app.rag.graph import parse_followups, parse_grades, parse_verdict
from app.rag.retrieval import RetrievedChunk

CHUNKS = [RetrievedChunk("d", "f.pdf", 1, i, f"text {i}", 1.0) for i in range(3)]


@pytest.mark.parametrize(
    ("reply", "kept"),
    [
        ("1,3", [0, 2]),
        ("2.", [1]),
        ("None.", []),
        (None, [0, 1, 2]),
        ("9", [0, 1, 2]),
        ("Source 1 is not relevant", [0, 1, 2]),
    ],
)
def test_parse_grades(reply: str | None, kept: list[int]) -> None:
    assert [c.chunk_index for c in parse_grades(reply, CHUNKS)] == kept


@pytest.mark.parametrize(
    ("reply", "verdict"), [("Yes", True), ("no.", False), ("maybe", None), (None, None)]
)
def test_parse_verdict(reply: str | None, verdict: bool | None) -> None:
    assert parse_verdict(reply) is verdict


def test_parse_followups_strips_markers_and_limits() -> None:
    reply = "Here you go:\n1. A?\n- B?\n2024 revenue?\nD?"
    assert parse_followups(reply) == ["A?", "B?", "2024 revenue?"]
    assert parse_followups(None) == []
