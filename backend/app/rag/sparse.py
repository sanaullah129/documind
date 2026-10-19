from langchain_qdrant import FastEmbedSparse

from app.core.config import Settings


def build_sparse_embeddings(settings: Settings) -> FastEmbedSparse:
    # Downloads the model on first use, so this is called at startup rather than per request.
    return FastEmbedSparse(model_name=settings.sparse_model)
