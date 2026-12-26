from datetime import UTC, datetime
from enum import StrEnum
from typing import Annotated, ClassVar

from beanie import Document, Indexed, PydanticObjectId
from pydantic import BaseModel, Field
from pymongo import ASCENDING, DESCENDING, IndexModel


def _now() -> datetime:
    return datetime.now(UTC)


class Role(StrEnum):
    USER = "user"
    ASSISTANT = "assistant"


class Citation(BaseModel):
    index: int  # the [n] marker used in the answer
    document_id: str
    filename: str
    page: int
    snippet: str


class Usage(BaseModel):
    input_tokens: int = 0
    output_tokens: int = 0
    total_tokens: int = 0


class Conversation(Document):
    user_id: Annotated[PydanticObjectId, Indexed()]
    title: str
    document_ids: list[PydanticObjectId] = Field(default_factory=list)
    created_at: datetime = Field(default_factory=_now)
    updated_at: datetime = Field(default_factory=_now)

    class Settings:
        name = "conversations"
        indexes: ClassVar[list[IndexModel]] = [
            IndexModel([("user_id", ASCENDING), ("updated_at", DESCENDING)])
        ]

    @property
    def uid(self) -> PydanticObjectId:
        if self.id is None:
            raise RuntimeError("Conversation is not persisted")
        return self.id


class Message(Document):
    conversation_id: PydanticObjectId
    user_id: PydanticObjectId
    role: Role
    content: str
    citations: list[Citation] = Field(default_factory=list)
    usage: Usage | None = None
    grounded: bool | None = None  # None: not checked
    followups: list[str] = Field(default_factory=list)
    created_at: datetime = Field(default_factory=_now)

    class Settings:
        name = "messages"
        indexes: ClassVar[list[IndexModel]] = [
            IndexModel([("conversation_id", ASCENDING), ("created_at", ASCENDING)])
        ]

    @property
    def uid(self) -> PydanticObjectId:
        if self.id is None:
            raise RuntimeError("Message is not persisted")
        return self.id
