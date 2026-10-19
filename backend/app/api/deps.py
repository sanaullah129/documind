from typing import Annotated

import jwt
from beanie import PydanticObjectId
from bson.errors import InvalidId
from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from langchain_core.embeddings import Embeddings
from langchain_core.language_models import BaseChatModel
from langchain_qdrant import SparseEmbeddings
from qdrant_client import QdrantClient

from app.core.config import Settings, get_settings
from app.core.errors import AppError
from app.core.security import decode_access_token
from app.models import User
from app.rag.retrieval import Reranker

_bearer = HTTPBearer(auto_error=False)


def _unauthorized() -> AppError:
    return AppError(401, "unauthorized", "Not authenticated")


async def get_current_user(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> User:
    if credentials is None:
        raise _unauthorized()
    try:
        user_id = PydanticObjectId(decode_access_token(credentials.credentials, settings))
    except (jwt.InvalidTokenError, InvalidId) as exc:
        raise _unauthorized() from exc
    user = await User.get(user_id)
    if user is None:
        raise _unauthorized()
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]


def get_qdrant(request: Request) -> QdrantClient:
    client: QdrantClient | None = request.app.state.qdrant
    if client is None:
        raise AppError(503, "vector_store_unavailable", "Vector store is not available")
    return client


def get_embeddings(request: Request) -> Embeddings:
    embeddings: Embeddings | None = request.app.state.embeddings
    if embeddings is None:
        raise AppError(503, "ai_not_configured", "Azure OpenAI is not configured")
    return embeddings


QdrantDep = Annotated[QdrantClient, Depends(get_qdrant)]
EmbeddingsDep = Annotated[Embeddings, Depends(get_embeddings)]


def get_chat_model(request: Request) -> BaseChatModel:
    model: BaseChatModel | None = request.app.state.chat_model
    if model is None:
        raise AppError(503, "ai_not_configured", "Azure OpenAI is not configured")
    return model


ChatModelDep = Annotated[BaseChatModel, Depends(get_chat_model)]


def get_sparse(request: Request) -> SparseEmbeddings:
    sparse: SparseEmbeddings | None = request.app.state.sparse
    if sparse is None:
        raise AppError(503, "sparse_model_unavailable", "Sparse search model is not available")
    return sparse


SparseDep = Annotated[SparseEmbeddings, Depends(get_sparse)]


def get_reranker(request: Request) -> Reranker | None:
    reranker: Reranker | None = request.app.state.reranker
    return reranker


RerankerDep = Annotated[Reranker | None, Depends(get_reranker)]
