import os
import shutil
import socket
import subprocess
import time
from collections.abc import AsyncIterator, Callable, Iterator
from pathlib import Path
from typing import Any
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fpdf import FPDF
from httpx import ASGITransport, AsyncClient
from langchain_core.embeddings import DeterministicFakeEmbedding
from pymongo import AsyncMongoClient, MongoClient
from qdrant_client import QdrantClient

from app.core.config import Settings
from app.core.database import init_db
from app.main import create_app
from app.rag.vectorstore import ensure_collection
from tests.fakes import FakeChatModel, FakeSparse

EMBED_DIMS = 32


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(
        _env_file=None,
        app_env="test",
        log_level="WARNING",
        upload_dir=str(tmp_path / "uploads"),
        embedding_dimensions=EMBED_DIMS,
        chunk_size=200,
        chunk_overlap=20,
        max_upload_mb=1,
        # Off by default so most tests see only the answer calls; test_agent turns them on.
        agent_grading=False,
        agent_verify=False,
        agent_followups=False,
    )


@pytest.fixture
def make_pdf() -> Callable[[list[str]], bytes]:
    def _make(pages: list[str]) -> bytes:
        pdf = FPDF()
        pdf.set_font("Helvetica", size=12)
        for text in pages:
            pdf.add_page()
            if text:
                pdf.multi_cell(0, 8, text)
        return bytes(pdf.output())

    return _make


@pytest.fixture
async def client(settings: Settings) -> AsyncIterator[AsyncClient]:
    app = create_app(settings)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        yield c


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


@pytest.fixture(scope="session")
def mongo_uri(tmp_path_factory: pytest.TempPathFactory) -> Iterator[str]:
    """Use TEST_MONGODB_URI if set (CI), otherwise start a throwaway local mongod."""
    external = os.environ.get("TEST_MONGODB_URI")
    if external:
        yield external
        return

    mongod = shutil.which("mongod")
    if mongod is None:
        pytest.skip("No MongoDB available: set TEST_MONGODB_URI or install mongod")

    port = _free_port()
    dbpath: Path = tmp_path_factory.mktemp("mongo")
    proc = subprocess.Popen(  # noqa: S603
        [mongod, "--dbpath", str(dbpath), "--port", str(port), "--bind_ip", "127.0.0.1"],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    uri = f"mongodb://127.0.0.1:{port}"
    try:
        deadline = time.monotonic() + 30
        while True:
            try:
                with MongoClient[dict[str, Any]](uri, serverSelectionTimeoutMS=500) as probe:
                    probe.admin.command("ping")
                break
            except Exception:
                if time.monotonic() > deadline or proc.poll() is not None:
                    raise
                time.sleep(0.2)
        yield uri
    finally:
        proc.terminate()
        proc.wait(timeout=15)


@pytest.fixture
async def db_name(mongo_uri: str) -> AsyncIterator[str]:
    name = f"documind_test_{uuid4().hex}"
    client: AsyncMongoClient[dict[str, Any]] = AsyncMongoClient(mongo_uri, tz_aware=True)
    await init_db(client, name)
    yield name
    await client.drop_database(name)
    await client.close()


@pytest.fixture
async def app(settings: Settings, db_name: str) -> AsyncIterator[FastAPI]:
    """App wired to a fresh MongoDB database, in-memory Qdrant and fake embeddings."""
    del db_name  # requesting it initialises Beanie against this test's database
    application = create_app(settings)
    qdrant = QdrantClient(location=":memory:")
    ensure_collection(qdrant, settings)
    application.state.qdrant = qdrant
    application.state.embeddings = DeterministicFakeEmbedding(size=EMBED_DIMS)
    application.state.sparse = FakeSparse()
    application.state.chat_model = FakeChatModel()
    yield application
    qdrant.close()


@pytest.fixture
async def db_client(app: FastAPI) -> AsyncIterator[AsyncClient]:
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        yield c
