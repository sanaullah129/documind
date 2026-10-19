from datetime import UTC, datetime
from typing import Annotated

from beanie import Document, Indexed, PydanticObjectId
from pydantic import Field


class User(Document):
    email: Annotated[str, Indexed(unique=True)]
    password_hash: str
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))

    class Settings:
        name = "users"

    @property
    def uid(self) -> PydanticObjectId:
        if self.id is None:
            raise RuntimeError("User is not persisted")
        return self.id
