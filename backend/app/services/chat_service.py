import json
import logging
import time
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from typing import Any, cast

import openai
from beanie import PydanticObjectId
from beanie.operators import In
from bson.errors import InvalidId
from langchain_core.messages import BaseMessage

from app.core.errors import AppError
from app.models import Citation, Conversation, Document, Message, Role, Usage, User
from app.rag.graph import CHAT_GRAPH, ChatDeps, ChatState, initial_state
from app.rag.memory import to_history_messages
from app.rag.retrieval import SNIPPET_CHARS, RetrievedChunk

logger = logging.getLogger(__name__)

DEFAULT_TITLE = "New conversation"
_TITLE_CHARS = 60


def _not_found() -> AppError:
    return AppError(404, "conversation_not_found", "Conversation not found")


async def create_conversation(
    user: User, title: str | None, document_ids: list[str]
) -> Conversation:
    try:
        wanted = {PydanticObjectId(d) for d in document_ids}
    except InvalidId as exc:
        raise AppError(404, "document_not_found", "Document not found") from exc
    if wanted:
        owned = await Document.find(
            In(Document.id, list(wanted)), Document.user_id == user.uid
        ).count()
        if owned != len(wanted):
            raise AppError(404, "document_not_found", "Document not found")
    conv = Conversation(user_id=user.uid, title=title or DEFAULT_TITLE, document_ids=sorted(wanted))
    await conv.insert()
    return conv


async def get_owned_conversation(user: User, conversation_id: str) -> Conversation:
    try:
        oid = PydanticObjectId(conversation_id)
    except InvalidId as exc:
        raise _not_found() from exc
    conv = await Conversation.find_one(Conversation.id == oid, Conversation.user_id == user.uid)
    if conv is None:
        raise _not_found()
    return conv


async def list_conversations(user: User, limit: int, offset: int) -> list[Conversation]:
    return (
        await Conversation.find(Conversation.user_id == user.uid)
        .sort("-updated_at")
        .skip(offset)
        .limit(limit)
        .to_list()
    )


async def list_messages(conv: Conversation) -> list[Message]:
    return await Message.find(Message.conversation_id == conv.uid).sort("created_at").to_list()


async def delete_conversation(conv: Conversation) -> None:
    await Message.find(Message.conversation_id == conv.uid).delete()
    await conv.delete()


async def load_history(conv: Conversation, turns: int) -> list[BaseMessage]:
    """The last `turns` exchanges before the message being answered, oldest first."""
    if turns == 0:
        return []
    recent = (
        await Message.find(Message.conversation_id == conv.uid)
        .sort("-created_at")
        .limit(turns * 2)
        .to_list()
    )
    return to_history_messages([(m.role, m.content) for m in reversed(recent)])


async def record_user_message(conv: Conversation, user: User, content: str) -> Message:
    message = Message(conversation_id=conv.uid, user_id=user.uid, role=Role.USER, content=content)
    await message.insert()
    if conv.title == DEFAULT_TITLE:
        conv.title = content[:_TITLE_CHARS]
    conv.updated_at = datetime.now(UTC)
    await conv.save()
    return message


def sse(event: str, data: dict[str, Any]) -> str:
    return f"event: {event}\ndata: {json.dumps(data)}\n\n"


def _describe_error(exc: Exception) -> tuple[str, str]:
    if isinstance(exc, openai.RateLimitError):
        return "rate_limited", "The AI service is busy. Please try again shortly."
    if isinstance(exc, openai.BadRequestError) and exc.code == "content_filter":
        return "content_filtered", "The request was blocked by the AI content filter."
    return "generation_failed", "The answer could not be generated. Please try again."


def _citations(chunks: list[RetrievedChunk]) -> list[Citation]:
    return [
        Citation(
            index=i,
            document_id=c.document_id,
            filename=c.filename,
            page=c.page,
            snippet=c.text[:SNIPPET_CHARS],
        )
        for i, c in enumerate(chunks, start=1)
    ]


async def stream_answer(
    conv: Conversation,
    user: User,
    question: str,
    deps: ChatDeps,
    history: list[BaseMessage],
) -> AsyncIterator[str]:
    """Run the chat graph and relay it as SSE frames.

    step* and token* while the graph runs, then citations and done; or a single error frame.
    """
    state = initial_state(question, history, str(user.uid), [str(d) for d in conv.document_ids])
    final = state
    started = time.perf_counter()
    try:
        async for mode, data in CHAT_GRAPH.astream(
            state, context=deps, stream_mode=["custom", "values"]
        ):
            if mode == "values":
                final = cast(ChatState, data)
            else:
                event = cast(dict[str, str], data)
                yield sse(event["type"], {k: v for k, v in event.items() if k != "type"})

        chunks = final["chunks"]
        raw_usage = final["usage"]
        usage = Usage(**raw_usage) if raw_usage else None
        citations = _citations(chunks)
        message = Message(
            conversation_id=conv.uid,
            user_id=user.uid,
            role=Role.ASSISTANT,
            content=final["answer"],
            citations=citations,
            usage=usage,
            grounded=final["grounded"],
            followups=final["followups"],
        )
        await message.insert()
        conv.updated_at = datetime.now(UTC)
        await conv.save()
        logger.info(
            "answer generated",
            extra={
                "conversation_id": str(conv.uid),
                "chunks": len(chunks),
                "search_mode": deps.settings.search_mode,
                "reranked": deps.reranker is not None,
                "retrieval_ms": final["retrieval_ms"],
                "rewrites": final["rewrites"],
                "grounded": final["grounded"],
                "total_ms": round((time.perf_counter() - started) * 1000, 1),
                "input_tokens": usage.input_tokens if usage else None,
                "output_tokens": usage.output_tokens if usage else None,
            },
        )
    except Exception as exc:
        logger.exception("Answer generation failed for conversation %s", conv.id)
        code, text = _describe_error(exc)
        yield sse("error", {"code": code, "message": text})
        return

    yield sse("citations", {"citations": [c.model_dump() for c in citations]})
    yield sse(
        "done",
        {
            "message_id": str(message.uid),
            "usage": usage.model_dump() if usage else None,
            "grounded": message.grounded,
            "followups": message.followups,
        },
    )
