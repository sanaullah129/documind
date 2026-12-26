"""The LangGraph chat workflow with its optional steps switched on."""

from collections.abc import Callable
from typing import Any

import pytest
from fastapi import FastAPI
from httpx import AsyncClient

from app.core.config import Settings
from app.rag.retrieval import NO_ANSWER
from tests.fakes import FakeChatModel
from tests.helpers import auth, parse_sse, upload

MakePdf = Callable[[list[str]], bytes]


@pytest.fixture(autouse=True)
def agentic(settings: Settings, monkeypatch: pytest.MonkeyPatch) -> None:
    for flag in ("agent_grading", "agent_verify", "agent_followups"):
        monkeypatch.setattr(settings, flag, True)


async def _ask(
    c: AsyncClient, make_pdf: MakePdf
) -> tuple[list[tuple[str, dict[str, Any]]], dict[str, Any]]:
    headers = await auth(c)
    await upload(c, headers, make_pdf(["apple orchard harvest season"]), name="a.pdf")
    await upload(c, headers, make_pdf(["zebra stripes camouflage"]), name="z.pdf")
    conv = (await c.post("/api/v1/conversations", headers=headers, json={})).json()
    url = f"/api/v1/conversations/{conv['id']}"
    res = await c.post(f"{url}/messages", headers=headers, json={"content": "zebra"})
    detail = (await c.get(url, headers=headers)).json()
    return parse_sse(res.text, steps=True), detail["messages"][-1]


def _steps(events: list[tuple[str, dict[str, Any]]]) -> list[str]:
    return [d["name"] for k, d in events if k == "step"]


async def test_full_path_verifies_and_suggests(db_client: AsyncClient, make_pdf: MakePdf) -> None:
    events, saved = await _ask(db_client, make_pdf)

    assert _steps(events) == ["retrieve", "grade", "generate", "verify", "suggest"]
    data = dict(events)
    assert [c["filename"] for c in data["citations"]["citations"]] == ["z.pdf"]
    assert data["done"]["grounded"] is True
    assert data["done"]["followups"] == ["What drove growth?", "Which region led?"]
    assert saved["grounded"] is True
    assert saved["followups"] == data["done"]["followups"]


async def test_irrelevant_results_trigger_a_rewrite(
    db_client: AsyncClient, app: FastAPI, make_pdf: MakePdf
) -> None:
    app.state.chat_model = FakeChatModel(grade_replies=["none", "1"], rewrite_reply="apple harvest")
    events, _ = await _ask(db_client, make_pdf)

    assert _steps(events)[:5] == ["retrieve", "grade", "rewrite", "retrieve", "grade"]
    assert dict(events)["citations"]["citations"][0]["filename"] == "a.pdf"


async def test_gives_up_after_the_rewrite_limit(
    db_client: AsyncClient, app: FastAPI, make_pdf: MakePdf
) -> None:
    app.state.chat_model = FakeChatModel(grade_replies=["none"])
    events, saved = await _ask(db_client, make_pdf)

    assert _steps(events) == ["retrieve", "grade", "rewrite", "retrieve", "grade"]
    assert saved["content"] == NO_ANSWER
    assert saved["citations"] == []
    assert saved["grounded"] is None


async def test_unsupported_answer_is_flagged(
    db_client: AsyncClient, app: FastAPI, make_pdf: MakePdf
) -> None:
    app.state.chat_model = FakeChatModel(verify_reply="No.")
    _, saved = await _ask(db_client, make_pdf)
    assert saved["grounded"] is False


async def test_failing_optional_steps_do_not_lose_the_answer(
    db_client: AsyncClient, app: FastAPI, make_pdf: MakePdf
) -> None:
    app.state.chat_model = FakeChatModel(agent_error=True)
    events, saved = await _ask(db_client, make_pdf)

    assert "done" in dict(events)
    assert saved["content"] == "Revenue grew [1]."
    assert saved["citations"]
    assert saved["grounded"] is None
    assert saved["followups"] == []
