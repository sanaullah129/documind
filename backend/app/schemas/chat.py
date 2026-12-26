from datetime import datetime
from typing import Annotated, Self

from pydantic import BaseModel, Field, StringConstraints

from app.models import Citation, Conversation, Message, Role, Usage


class CreateConversationRequest(BaseModel):
    title: Annotated[str, StringConstraints(strip_whitespace=True, max_length=120)] | None = None
    document_ids: list[str] = Field(default_factory=list, max_length=50)


class SendMessageRequest(BaseModel):
    content: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4000)]


class MessageResponse(BaseModel):
    id: str
    role: Role
    content: str
    citations: list[Citation]
    usage: Usage | None
    grounded: bool | None
    followups: list[str]
    created_at: datetime

    @classmethod
    def from_message(cls, m: Message) -> Self:
        return cls(
            id=str(m.uid),
            role=m.role,
            content=m.content,
            citations=m.citations,
            usage=m.usage,
            grounded=m.grounded,
            followups=m.followups,
            created_at=m.created_at,
        )


class ConversationResponse(BaseModel):
    id: str
    title: str
    document_ids: list[str]
    created_at: datetime
    updated_at: datetime

    @classmethod
    def from_conversation(cls, c: Conversation) -> Self:
        return cls(
            id=str(c.uid),
            title=c.title,
            document_ids=[str(d) for d in c.document_ids],
            created_at=c.created_at,
            updated_at=c.updated_at,
        )


class ConversationDetail(ConversationResponse):
    messages: list[MessageResponse]
