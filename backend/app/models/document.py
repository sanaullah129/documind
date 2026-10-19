from datetime import UTC, datetime
from enum import StrEnum
from typing import Annotated, ClassVar

from beanie import Document as BeanieDocument
from beanie import Indexed, PydanticObjectId
from pydantic import Field
from pymongo import DESCENDING, IndexModel


class DocumentStatus(StrEnum):
    PENDING = "pending"
    PROCESSING = "processing"
    READY = "ready"
    FAILED = "failed"


class Document(BeanieDocument):
    user_id: Annotated[PydanticObjectId, Indexed()]
    filename: str
    size_bytes: int
    storage_path: str
    status: DocumentStatus = DocumentStatus.PENDING
    error: str | None = None
    page_count: int | None = None
    chunk_count: int | None = None
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(UTC))

    class Settings:
        name = "documents"
        indexes: ClassVar[list[IndexModel]] = [
            IndexModel([("user_id", 1), ("created_at", DESCENDING)])
        ]

    @property
    def uid(self) -> PydanticObjectId:
        if self.id is None:
            raise RuntimeError("Document is not persisted")
        return self.id
