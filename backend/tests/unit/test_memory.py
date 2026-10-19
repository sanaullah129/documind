from langchain_core.messages import AIMessage, HumanMessage

from app.models import Role
from app.rag.memory import (
    MAX_HISTORY_CHARS,
    MAX_QUERY_CHARS,
    condense_question,
    to_history_messages,
)
from tests.fakes import FakeChatModel


def test_history_roles_map_to_message_types() -> None:
    msgs = to_history_messages([(Role.USER, "q"), (Role.ASSISTANT, "a")])
    assert isinstance(msgs[0], HumanMessage)
    assert isinstance(msgs[1], AIMessage)
    assert [m.content for m in msgs] == ["q", "a"]


def test_history_messages_are_truncated() -> None:
    (msg,) = to_history_messages([(Role.ASSISTANT, "x" * (MAX_HISTORY_CHARS + 50))])
    assert len(str(msg.content)) == MAX_HISTORY_CHARS


async def test_no_history_skips_the_model_call() -> None:
    chat = FakeChatModel()
    assert await condense_question(chat, [], "What about Q3?") == "What about Q3?"
    assert chat.seen == []


async def test_condense_returns_rewritten_question() -> None:
    chat = FakeChatModel(condense_reply="  What was revenue in Q3?  ")
    history = to_history_messages([(Role.USER, "Revenue in Q2?"), (Role.ASSISTANT, "It was 5M.")])
    assert await condense_question(chat, history, "What about Q3?") == "What was revenue in Q3?"
    system, *middle, last = chat.seen[0]
    assert "standalone question" in str(system.content)
    assert [m.content for m in middle] == ["Revenue in Q2?", "It was 5M."]
    assert last.content == "What about Q3?"


async def test_condense_falls_back_on_error() -> None:
    chat = FakeChatModel(condense_error=True)
    history = to_history_messages([(Role.USER, "hi")])
    assert await condense_question(chat, history, "and then?") == "and then?"


async def test_condense_falls_back_on_blank_reply() -> None:
    chat = FakeChatModel(condense_reply="   ")
    history = to_history_messages([(Role.USER, "hi")])
    assert await condense_question(chat, history, "and then?") == "and then?"


async def test_condense_caps_query_length() -> None:
    chat = FakeChatModel(condense_reply="y" * (MAX_QUERY_CHARS + 100))
    history = to_history_messages([(Role.USER, "hi")])
    assert len(await condense_question(chat, history, "q")) == MAX_QUERY_CHARS
