from typing import Any

from beanie import init_beanie
from pymongo import AsyncMongoClient

from app.models import DOCUMENT_MODELS


def create_client(uri: str) -> AsyncMongoClient[dict[str, Any]]:
    return AsyncMongoClient(uri, tz_aware=True)


async def init_db(client: AsyncMongoClient[dict[str, Any]], db_name: str) -> None:
    await init_beanie(database=client[db_name], document_models=DOCUMENT_MODELS)
