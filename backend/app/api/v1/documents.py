from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Depends, File, Query, UploadFile, status

from app.api.deps import CurrentUser, EmbeddingsDep, QdrantDep, SparseDep
from app.api.rate_limit import limit_by_user
from app.api.v1.auth import SettingsDep
from app.schemas.document import DocumentResponse
from app.services import document_service
from app.services.ingestion_service import ingest_document

router = APIRouter(prefix="/documents", tags=["documents"])


@router.post(
    "",
    response_model=DocumentResponse,
    status_code=status.HTTP_202_ACCEPTED,
    dependencies=[Depends(limit_by_user("upload", "rate_limit_upload_per_minute"))],
)
async def upload_document(
    file: Annotated[UploadFile, File()],
    background_tasks: BackgroundTasks,
    user: CurrentUser,
    settings: SettingsDep,
    qdrant: QdrantDep,
    embeddings: EmbeddingsDep,
    sparse: SparseDep,
) -> DocumentResponse:
    doc = await document_service.create_document(user, file, settings)
    background_tasks.add_task(ingest_document, doc.uid, qdrant, embeddings, sparse, settings)
    return DocumentResponse.from_document(doc)


@router.get("", response_model=list[DocumentResponse])
async def list_documents(
    user: CurrentUser,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> list[DocumentResponse]:
    docs = await document_service.list_documents(user, limit, offset)
    return [DocumentResponse.from_document(d) for d in docs]


@router.get("/{document_id}", response_model=DocumentResponse)
async def get_document(document_id: str, user: CurrentUser) -> DocumentResponse:
    return DocumentResponse.from_document(
        await document_service.get_owned_document(user, document_id)
    )


@router.post(
    "/{document_id}/retry", response_model=DocumentResponse, status_code=status.HTTP_202_ACCEPTED
)
async def retry_document(
    document_id: str,
    background_tasks: BackgroundTasks,
    user: CurrentUser,
    settings: SettingsDep,
    qdrant: QdrantDep,
    embeddings: EmbeddingsDep,
    sparse: SparseDep,
) -> DocumentResponse:
    doc = await document_service.get_owned_document(user, document_id)
    doc = await document_service.mark_for_retry(doc)
    background_tasks.add_task(ingest_document, doc.uid, qdrant, embeddings, sparse, settings)
    return DocumentResponse.from_document(doc)


@router.delete("/{document_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_document(
    document_id: str, user: CurrentUser, settings: SettingsDep, qdrant: QdrantDep
) -> None:
    doc = await document_service.get_owned_document(user, document_id)
    await document_service.delete_document(doc, qdrant, settings)
