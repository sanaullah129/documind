import asyncio
import logging
from datetime import UTC, datetime
from pathlib import Path

from beanie import PydanticObjectId
from beanie.operators import In
from langchain_core.embeddings import Embeddings
from langchain_qdrant import RetrievalMode, SparseEmbeddings
from qdrant_client import QdrantClient

from app.core.config import Settings
from app.models import Document, DocumentStatus
from app.rag.loaders import IngestionError, load_pdf_pages
from app.rag.splitter import split_pages
from app.rag.vectorstore import delete_document_vectors, get_vector_store, index_chunks

logger = logging.getLogger(__name__)

_NO_TEXT = "No extractable text found (scanned PDFs are not supported)"


def _run_pipeline(
    doc: Document,
    qdrant: QdrantClient,
    embeddings: Embeddings,
    sparse: SparseEmbeddings,
    settings: Settings,
) -> tuple[int, int]:
    pages = load_pdf_pages(Path(doc.storage_path))
    chunks = split_pages(pages, settings.chunk_size, settings.chunk_overlap)
    if not chunks:
        raise IngestionError(_NO_TEXT)
    index_chunks(
        # Always index both vectors so the search mode can be switched without re-indexing.
        get_vector_store(qdrant, embeddings, sparse, settings, mode=RetrievalMode.HYBRID),
        qdrant,
        settings,
        user_id=str(doc.user_id),
        document_id=str(doc.uid),
        filename=doc.filename,
        chunks=chunks,
    )
    return len(pages), len(chunks)


async def _fail(doc: Document, message: str) -> None:
    doc.status = DocumentStatus.FAILED
    doc.error = message
    doc.updated_at = datetime.now(UTC)
    await doc.save()


async def ingest_document(
    document_id: PydanticObjectId,
    qdrant: QdrantClient,
    embeddings: Embeddings,
    sparse: SparseEmbeddings,
    settings: Settings,
) -> None:
    doc = await Document.get(document_id)
    if doc is None:
        return
    doc.status = DocumentStatus.PROCESSING
    doc.updated_at = datetime.now(UTC)
    await doc.save()

    try:
        page_count, chunk_count = await asyncio.to_thread(
            _run_pipeline, doc, qdrant, embeddings, sparse, settings
        )
    except IngestionError as exc:
        await _fail(doc, str(exc))
        return
    except Exception:
        logger.exception("Ingestion failed for document %s", document_id)
        # Do not leave a partial set of vectors behind.
        await asyncio.to_thread(delete_document_vectors, qdrant, settings, str(document_id))
        await _fail(doc, "Ingestion failed. Please retry.")
        return

    doc.status = DocumentStatus.READY
    doc.error = None
    doc.page_count = page_count
    doc.chunk_count = chunk_count
    doc.updated_at = datetime.now(UTC)
    await doc.save()


async def fail_interrupted_documents() -> None:
    """Background tasks do not survive a restart, so unfinished documents are marked failed."""
    await Document.find(
        In(Document.status, [DocumentStatus.PENDING, DocumentStatus.PROCESSING])
    ).update(
        {
            "$set": {
                "status": DocumentStatus.FAILED.value,
                "error": "Interrupted by a server restart. Please retry.",
                "updated_at": datetime.now(UTC),
            }
        }
    )
