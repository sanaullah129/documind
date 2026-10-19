import asyncio
import json
import logging
import time
from collections.abc import AsyncIterator
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

import openai
from beanie import PydanticObjectId
from beanie.operators import In
from bson.errors import InvalidId
from langchain_core.embeddings import Embeddings
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessageChunk, BaseMessage
from langchain_qdrant import SparseEmbeddings
from qdrant_client import QdrantClient

from app.core.config import Settings
from app.core.errors import AppError
from app.models import Citation, Conversation, Document, Message, Role, Usage, User
from app.rag.memory import condense_question, to_history_messages
from app.rag.retrieval import (
    ANSWER_PROMPT,
    NO_ANSWER,
    SNIPPET_CHARS,
    Reranker,
    RetrievedChunk,
    format_context,
    retrieve_chunks,
)
from app.rag.vectorstore import get_vector_store, search_mode

logger = logging.getLogger(__name__)

DEFAULT_TITLE = "New conversation"
_TITLE_CHARS = 60


@dataclass(frozen=True)
class ChatDeps:
    qdrant: QdrantClient
    embeddings: Embeddings
    sparse: SparseEmbeddings
    chat_model: BaseChatModel
    settings: Settings
    reranker: Reranker | None = None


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
    """Yield SSE frames: token*, citations, done; or a single error frame on failure."""
    answer = ""
    usage: Usage | None = None
    started = time.perf_counter()
    try:
        search_query = await condense_question(deps.chat_model, history, question)
        store = get_vector_store(
            deps.qdrant,
            deps.embeddings,
            deps.sparse,
            deps.settings,
            mode=search_mode(deps.settings),
        )
        chunks = await asyncio.to_thread(
            lambda: retrieve_chunks(
                store,
                search_query,
                user_id=str(user.uid),
                document_ids=[str(d) for d in conv.document_ids],
                k=deps.settings.retrieval_top_k,
                reranker=deps.reranker,
                candidates=deps.settings.rerank_candidates,
            )
        )
        retrieval_ms = round((time.perf_counter() - started) * 1000, 1)

        if not chunks:
            answer = NO_ANSWER
            yield sse("token", {"text": answer})
        else:
            chain = ANSWER_PROMPT | deps.chat_model
            inputs = {"context": format_context(chunks), "question": question, "history": history}
            async for part in chain.astream(inputs):
                if not isinstance(part, AIMessageChunk):
                    continue
                if isinstance(part.content, str) and part.content:
                    answer += part.content
                    yield sse("token", {"text": part.content})
                if part.usage_metadata:
                    meta = part.usage_metadata
                    usage = Usage(
                        input_tokens=meta["input_tokens"],
                        output_tokens=meta["output_tokens"],
                        total_tokens=meta["total_tokens"],
                    )

        citations = _citations(chunks)
        message = Message(
            conversation_id=conv.uid,
            user_id=user.uid,
            role=Role.ASSISTANT,
            content=answer,
            citations=citations,
            usage=usage,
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
                "retrieval_ms": retrieval_ms,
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
        {"message_id": str(message.uid), "usage": usage.model_dump() if usage else None},
    )
