from typing import Annotated

from fastapi import APIRouter, Depends, Query, status
from fastapi.responses import StreamingResponse

from app.api.deps import (
    ChatModelDep,
    CurrentUser,
    EmbeddingsDep,
    QdrantDep,
    RerankerDep,
    SparseDep,
)
from app.api.rate_limit import limit_by_user
from app.api.v1.auth import SettingsDep
from app.schemas.chat import (
    ConversationDetail,
    ConversationResponse,
    CreateConversationRequest,
    MessageResponse,
    SendMessageRequest,
)
from app.services import chat_service
from app.services.chat_service import ChatDeps

router = APIRouter(prefix="/conversations", tags=["conversations"])


@router.post("", response_model=ConversationResponse, status_code=status.HTTP_201_CREATED)
async def create_conversation(
    body: CreateConversationRequest, user: CurrentUser
) -> ConversationResponse:
    conv = await chat_service.create_conversation(user, body.title, body.document_ids)
    return ConversationResponse.from_conversation(conv)


@router.get("", response_model=list[ConversationResponse])
async def list_conversations(
    user: CurrentUser,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> list[ConversationResponse]:
    convs = await chat_service.list_conversations(user, limit, offset)
    return [ConversationResponse.from_conversation(c) for c in convs]


@router.get("/{conversation_id}", response_model=ConversationDetail)
async def get_conversation(conversation_id: str, user: CurrentUser) -> ConversationDetail:
    conv = await chat_service.get_owned_conversation(user, conversation_id)
    messages = await chat_service.list_messages(conv)
    base = ConversationResponse.from_conversation(conv)
    return ConversationDetail(
        **base.model_dump(), messages=[MessageResponse.from_message(m) for m in messages]
    )


@router.delete("/{conversation_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_conversation(conversation_id: str, user: CurrentUser) -> None:
    conv = await chat_service.get_owned_conversation(user, conversation_id)
    await chat_service.delete_conversation(conv)


@router.post(
    "/{conversation_id}/messages",
    dependencies=[Depends(limit_by_user("chat", "rate_limit_chat_per_minute"))],
)
async def send_message(
    conversation_id: str,
    body: SendMessageRequest,
    user: CurrentUser,
    settings: SettingsDep,
    qdrant: QdrantDep,
    embeddings: EmbeddingsDep,
    sparse: SparseDep,
    chat_model: ChatModelDep,
    reranker: RerankerDep,
) -> StreamingResponse:
    # Everything that can fail with a normal HTTP error happens before streaming starts.
    conv = await chat_service.get_owned_conversation(user, conversation_id)
    history = await chat_service.load_history(conv, settings.chat_history_turns)
    await chat_service.record_user_message(conv, user, body.content)
    deps = ChatDeps(
        qdrant=qdrant,
        embeddings=embeddings,
        sparse=sparse,
        chat_model=chat_model,
        settings=settings,
        reranker=reranker,
    )
    return StreamingResponse(
        chat_service.stream_answer(conv, user, body.content, deps, history),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
