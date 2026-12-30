from langchain_openai import AzureOpenAIEmbeddings
from pydantic import SecretStr

from app.core.config import Settings


def build_embeddings(settings: Settings) -> AzureOpenAIEmbeddings:
    if (
        not settings.azure_openai_endpoint
        or not settings.azure_openai_embedding_deployment
        or settings.azure_openai_api_key is None
    ):
        raise ValueError("Azure OpenAI embeddings are not configured")
    return AzureOpenAIEmbeddings(
        azure_endpoint=settings.azure_openai_endpoint,
        openai_api_key=SecretStr(settings.azure_openai_api_key.get_secret_value()),
        openai_api_version=settings.azure_openai_api_version,
        deployment=settings.azure_openai_embedding_deployment,
        # text-embedding-3-* accept a dimensions override; the deployment must match the setting.
        dimensions=settings.embedding_dimensions if settings.azure_openai_send_dimensions else None,
    )
