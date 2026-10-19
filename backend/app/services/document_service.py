import asyncio
from datetime import UTC, datetime
from pathlib import Path

from beanie import PydanticObjectId
from bson.errors import InvalidId
from fastapi import UploadFile
from qdrant_client import QdrantClient

from app.core.config import Settings
from app.core.errors import AppError
from app.models import Document, DocumentStatus, User
from app.rag.vectorstore import delete_document_vectors
from app.storage import file_store


def _not_found() -> AppError:
    return AppError(404, "document_not_found", "Document not found")


async def create_document(user: User, upload: UploadFile, settings: Settings) -> Document:
    if upload.content_type != "application/pdf":
        raise AppError(415, "unsupported_media_type", "Only PDF files are supported")
    path, size = await file_store.save_pdf(upload, settings.upload_dir, settings.max_upload_bytes)
    filename = Path(upload.filename or "document.pdf").name[:255] or "document.pdf"
    doc = Document(user_id=user.uid, filename=filename, size_bytes=size, storage_path=path)
    try:
        await doc.insert()
    except BaseException:
        await file_store.delete_file(path)
        raise
    return doc


async def get_owned_document(user: User, document_id: str) -> Document:
    try:
        oid = PydanticObjectId(document_id)
    except InvalidId as exc:
        raise _not_found() from exc
    # Filtering by owner makes other users' documents indistinguishable from missing ones.
    doc = await Document.find_one(Document.id == oid, Document.user_id == user.uid)
    if doc is None:
        raise _not_found()
    return doc


async def list_documents(user: User, limit: int, offset: int) -> list[Document]:
    return (
        await Document.find(Document.user_id == user.uid)
        .sort("-created_at")
        .skip(offset)
        .limit(limit)
        .to_list()
    )


async def mark_for_retry(doc: Document) -> Document:
    if doc.status != DocumentStatus.FAILED:
        raise AppError(409, "not_failed", "Only failed documents can be retried")
    doc.status = DocumentStatus.PENDING
    doc.error = None
    doc.updated_at = datetime.now(UTC)
    await doc.save()
    return doc


async def delete_document(doc: Document, qdrant: QdrantClient, settings: Settings) -> None:
    await asyncio.to_thread(delete_document_vectors, qdrant, settings, str(doc.uid))
    await file_store.delete_file(doc.storage_path)
    await doc.delete()
