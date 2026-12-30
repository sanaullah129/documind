import uuid

from langchain_core.documents import Document as LCDocument
from langchain_core.embeddings import Embeddings
from langchain_qdrant import QdrantVectorStore, RetrievalMode, SparseEmbeddings
from qdrant_client import QdrantClient, models

from app.core.config import Settings
from app.rag.splitter import Chunk

DENSE_VECTOR = "dense"
SPARSE_VECTOR = "sparse"
_NAMESPACE = uuid.UUID("6f1b6a5e-3c1d-4c9a-9d0e-0b3a6c2d7e11")


def create_qdrant_client(settings: Settings) -> QdrantClient:
    if settings.qdrant_url == ":memory:":
        return QdrantClient(location=":memory:")
    key = settings.qdrant_api_key
    return QdrantClient(url=settings.qdrant_url, api_key=key.get_secret_value() if key else None)


def chunk_point_id(document_id: str, chunk_index: int) -> str:
    """Deterministic so re-ingesting a document overwrites rather than duplicates."""
    return str(uuid.uuid5(_NAMESPACE, f"{document_id}:{chunk_index}"))


def ensure_collection(client: QdrantClient, settings: Settings) -> None:
    name = settings.qdrant_collection
    if client.collection_exists(name):
        return
    # The sparse vector is declared now so hybrid search (M4) needs no re-indexing.
    client.create_collection(
        collection_name=name,
        vectors_config={
            DENSE_VECTOR: models.VectorParams(
                size=settings.embedding_dimensions, distance=models.Distance.COSINE
            )
        },
        sparse_vectors_config={
            SPARSE_VECTOR: models.SparseVectorParams(modifier=models.Modifier.IDF)
        },
    )
    for field in ("metadata.user_id", "metadata.document_id"):
        client.create_payload_index(name, field, models.PayloadSchemaType.KEYWORD)


def search_mode(settings: Settings) -> RetrievalMode:
    return RetrievalMode.HYBRID if settings.search_mode == "hybrid" else RetrievalMode.DENSE


def get_vector_store(
    client: QdrantClient,
    embeddings: Embeddings,
    sparse: SparseEmbeddings,
    settings: Settings,
    *,
    mode: RetrievalMode,
) -> QdrantVectorStore:
    return QdrantVectorStore(
        client=client,
        collection_name=settings.qdrant_collection,
        embedding=embeddings,
        sparse_embedding=sparse,
        vector_name=DENSE_VECTOR,
        sparse_vector_name=SPARSE_VECTOR,
        retrieval_mode=mode,
    )


def _document_filter(document_id: str) -> models.Filter:
    return models.Filter(
        must=[
            models.FieldCondition(
                key="metadata.document_id", match=models.MatchValue(value=document_id)
            )
        ]
    )


def delete_document_vectors(client: QdrantClient, settings: Settings, document_id: str) -> None:
    client.delete(
        collection_name=settings.qdrant_collection,
        points_selector=models.FilterSelector(filter=_document_filter(document_id)),
    )


def count_document_vectors(client: QdrantClient, settings: Settings, document_id: str) -> int:
    return client.count(
        collection_name=settings.qdrant_collection,
        count_filter=_document_filter(document_id),
        exact=True,
    ).count


def index_chunks(
    store: QdrantVectorStore,
    client: QdrantClient,
    settings: Settings,
    *,
    user_id: str,
    document_id: str,
    filename: str,
    chunks: list[Chunk],
) -> None:
    delete_document_vectors(client, settings, document_id)
    docs = [
        LCDocument(
            page_content=c.text,
            metadata={
                "user_id": user_id,
                "document_id": document_id,
                "filename": filename,
                "page": c.page,
                "chunk_index": c.chunk_index,
            },
        )
        for c in chunks
    ]
    ids = [chunk_point_id(document_id, c.chunk_index) for c in chunks]
    store.add_documents(docs, ids=ids)
