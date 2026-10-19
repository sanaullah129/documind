from datetime import datetime

from pydantic import BaseModel

from app.models import Document, DocumentStatus


class DocumentResponse(BaseModel):
    id: str
    filename: str
    size_bytes: int
    status: DocumentStatus
    error: str | None
    page_count: int | None
    chunk_count: int | None
    created_at: datetime
    updated_at: datetime

    @classmethod
    def from_document(cls, doc: Document) -> "DocumentResponse":
        return cls(
            id=str(doc.uid),
            filename=doc.filename,
            size_bytes=doc.size_bytes,
            status=doc.status,
            error=doc.error,
            page_count=doc.page_count,
            chunk_count=doc.chunk_count,
            created_at=doc.created_at,
            updated_at=doc.updated_at,
        )
