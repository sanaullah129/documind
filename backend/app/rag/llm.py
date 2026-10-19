from langchain_openai import AzureChatOpenAI
from pydantic import SecretStr

from app.core.config import Settings


def build_chat_model(settings: Settings) -> AzureChatOpenAI:
    if (
        not settings.azure_openai_endpoint
        or not settings.azure_openai_chat_deployment
        or settings.azure_openai_api_key is None
    ):
        raise ValueError("Azure OpenAI chat is not configured")
    return AzureChatOpenAI(
        azure_endpoint=settings.azure_openai_endpoint,
        openai_api_key=SecretStr(settings.azure_openai_api_key.get_secret_value()),
        openai_api_version=settings.azure_openai_api_version,
        azure_deployment=settings.azure_openai_chat_deployment,
        temperature=0,
        max_retries=3,  # backs off on 429s
        timeout=60,
        stream_usage=True,
    )
