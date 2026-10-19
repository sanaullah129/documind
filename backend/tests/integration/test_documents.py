from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from beanie import PydanticObjectId
from fastapi import FastAPI
from httpx import AsyncClient
from langchain_core.embeddings import DeterministicFakeEmbedding

from app.core.config import Settings
from app.models import Document, DocumentStatus
from app.rag.vectorstore import count_document_vectors
from app.services.ingestion_service import ingest_document
from tests.conftest import EMBED_DIMS
from tests.fakes import FailingEmbeddings, FakeSparse
from tests.helpers import auth, upload

MakePdf = Callable[[list[str]], bytes]

LONG_TEXT = "Quarterly revenue grew strongly across all regions. " * 20


class TestUpload:
    async def test_ingests_pdf_in_background(
        self, db_client: AsyncClient, app: FastAPI, settings: Settings, make_pdf: MakePdf
    ) -> None:
        headers = await auth(db_client)
        res = await upload(db_client, headers, make_pdf([LONG_TEXT, "Second page content here."]))
        assert res.status_code == 202
        created = res.json()
        assert created["status"] == "pending"
        assert created["filename"] == "report.pdf"

        got = (await db_client.get(f"/api/v1/documents/{created['id']}", headers=headers)).json()
        assert got["status"] == "ready"
        assert got["page_count"] == 2
        assert got["chunk_count"] > 2
        assert got["error"] is None
        assert (
            count_document_vectors(app.state.qdrant, settings, created["id"]) == got["chunk_count"]
        )

    async def test_vectors_carry_owner_and_page_metadata(
        self, db_client: AsyncClient, app: FastAPI, settings: Settings, make_pdf: MakePdf
    ) -> None:
        headers = await auth(db_client)
        doc_id = (await upload(db_client, headers, make_pdf(["Hello world"]))).json()["id"]
        me = (await db_client.get("/api/v1/auth/me", headers=headers)).json()
        points, _ = app.state.qdrant.scroll(settings.qdrant_collection, with_payload=True)
        meta = points[0].payload["metadata"]
        assert meta["user_id"] == me["id"]
        assert meta["document_id"] == doc_id
        assert meta["page"] == 1
        assert meta["filename"] == "report.pdf"

    async def test_storage_name_is_server_generated(
        self, db_client: AsyncClient, settings: Settings, make_pdf: MakePdf
    ) -> None:
        headers = await auth(db_client)
        await upload(db_client, headers, make_pdf(["x"]), name="../../etc/passwd.pdf")
        doc = await Document.find_one()
        assert doc is not None
        assert doc.filename == "passwd.pdf"
        assert Path(doc.storage_path).parent == Path(settings.upload_dir)
        assert Path(doc.storage_path).exists()

    async def test_file_removed_if_record_cannot_be_saved(
        self,
        db_client: AsyncClient,
        settings: Settings,
        make_pdf: MakePdf,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        async def boom(*_: Any, **__: Any) -> None:
            raise RuntimeError("db down")

        headers = await auth(db_client)
        monkeypatch.setattr(Document, "insert", boom)
        with pytest.raises(RuntimeError, match="db down"):
            await upload(db_client, headers, make_pdf(["x"]))
        assert list(Path(settings.upload_dir).glob("*")) == []

    async def test_requires_auth(self, db_client: AsyncClient, make_pdf: MakePdf) -> None:
        res = await upload(db_client, {}, make_pdf(["x"]))
        assert res.status_code == 401

    async def test_rejects_wrong_content_type(self, db_client: AsyncClient) -> None:
        headers = await auth(db_client)
        res = await upload(db_client, headers, b"hello", content_type="text/plain")
        assert res.status_code == 415

    async def test_rejects_non_pdf_bytes(self, db_client: AsyncClient) -> None:
        headers = await auth(db_client)
        res = await upload(db_client, headers, b"<html>not a pdf</html>")
        assert res.status_code == 400
        assert res.json()["error"]["code"] == "invalid_pdf"

    async def test_rejects_empty_file(self, db_client: AsyncClient) -> None:
        headers = await auth(db_client)
        assert (await upload(db_client, headers, b"")).status_code == 400

    async def test_rejects_oversized_file_and_cleans_up(
        self, db_client: AsyncClient, settings: Settings
    ) -> None:
        headers = await auth(db_client)
        res = await upload(db_client, headers, b"%PDF-" + b"0" * (1024 * 1024))
        assert res.status_code == 413
        assert res.json()["error"]["code"] == "file_too_large"
        assert list(Path(settings.upload_dir).glob("*")) == []
        assert await Document.find_all().count() == 0

    async def test_missing_file_field(self, db_client: AsyncClient) -> None:
        headers = await auth(db_client)
        res = await db_client.post("/api/v1/documents", headers=headers)
        assert res.status_code == 422

    async def test_unavailable_when_ai_not_configured(
        self, db_client: AsyncClient, app: FastAPI, make_pdf: MakePdf
    ) -> None:
        headers = await auth(db_client)
        app.state.embeddings = None
        res = await upload(db_client, headers, make_pdf(["x"]))
        assert res.status_code == 503
        assert res.json()["error"]["code"] == "ai_not_configured"
        assert await Document.find_all().count() == 0

    async def test_unavailable_when_sparse_model_missing(
        self, db_client: AsyncClient, app: FastAPI, make_pdf: MakePdf
    ) -> None:
        headers = await auth(db_client)
        app.state.sparse = None
        res = await upload(db_client, headers, make_pdf(["x"]))
        assert res.status_code == 503
        assert res.json()["error"]["code"] == "sparse_model_unavailable"
        assert await Document.find_all().count() == 0

    async def test_unavailable_when_vector_store_missing(
        self, db_client: AsyncClient, app: FastAPI, make_pdf: MakePdf
    ) -> None:
        headers = await auth(db_client)
        app.state.qdrant = None
        res = await upload(db_client, headers, make_pdf(["x"]))
        assert res.status_code == 503


class TestIngestionFailures:
    async def test_pdf_without_text_fails_with_clear_message(
        self, db_client: AsyncClient, make_pdf: MakePdf
    ) -> None:
        headers = await auth(db_client)
        doc_id = (await upload(db_client, headers, make_pdf([""]))).json()["id"]
        got = (await db_client.get(f"/api/v1/documents/{doc_id}", headers=headers)).json()
        assert got["status"] == "failed"
        assert "No extractable text" in got["error"]

    async def test_corrupt_pdf_fails(self, db_client: AsyncClient) -> None:
        headers = await auth(db_client)
        doc_id = (await upload(db_client, headers, b"%PDF-1.4 garbage")).json()["id"]
        got = (await db_client.get(f"/api/v1/documents/{doc_id}", headers=headers)).json()
        assert got["status"] == "failed"
        assert "could not be read" in got["error"]

    async def test_unexpected_error_is_hidden_and_retry_recovers(
        self,
        db_client: AsyncClient,
        app: FastAPI,
        settings: Settings,
        make_pdf: MakePdf,
    ) -> None:
        headers = await auth(db_client)
        good = app.state.embeddings
        app.state.embeddings = FailingEmbeddings()

        doc_id = (await upload(db_client, headers, make_pdf([LONG_TEXT]))).json()["id"]
        failed = (await db_client.get(f"/api/v1/documents/{doc_id}", headers=headers)).json()
        assert failed["status"] == "failed"
        assert failed["error"] == "Ingestion failed. Please retry."
        assert "secret internal detail" not in str(failed)
        assert count_document_vectors(app.state.qdrant, settings, doc_id) == 0

        app.state.embeddings = good
        retry = await db_client.post(f"/api/v1/documents/{doc_id}/retry", headers=headers)
        assert retry.status_code == 202
        assert retry.json()["status"] == "pending"
        ready = (await db_client.get(f"/api/v1/documents/{doc_id}", headers=headers)).json()
        assert ready["status"] == "ready"
        assert ready["error"] is None

    async def test_retry_only_allowed_for_failed(
        self, db_client: AsyncClient, make_pdf: MakePdf
    ) -> None:
        headers = await auth(db_client)
        doc_id = (await upload(db_client, headers, make_pdf(["fine text"]))).json()["id"]
        res = await db_client.post(f"/api/v1/documents/{doc_id}/retry", headers=headers)
        assert res.status_code == 409
        assert res.json()["error"]["code"] == "not_failed"

    async def test_reingesting_does_not_duplicate_vectors(
        self,
        db_client: AsyncClient,
        app: FastAPI,
        settings: Settings,
        make_pdf: MakePdf,
    ) -> None:
        headers = await auth(db_client)
        doc_id = (await upload(db_client, headers, make_pdf([LONG_TEXT]))).json()["id"]
        before = count_document_vectors(app.state.qdrant, settings, doc_id)
        doc = await Document.find_one()
        assert doc is not None
        await ingest_document(
            doc.uid,
            app.state.qdrant,
            DeterministicFakeEmbedding(size=EMBED_DIMS),
            FakeSparse(),
            settings,
        )
        assert count_document_vectors(app.state.qdrant, settings, doc_id) == before

    async def test_ingest_ignores_missing_document(self, app: FastAPI, settings: Settings) -> None:
        await ingest_document(
            PydanticObjectId(),
            app.state.qdrant,
            app.state.embeddings,
            app.state.sparse,
            settings,
        )


class TestListGetDelete:
    async def test_list_is_scoped_to_owner_newest_first(
        self, db_client: AsyncClient, make_pdf: MakePdf
    ) -> None:
        alice = await auth(db_client)
        bob = await auth(db_client, "bob@example.com")
        await upload(db_client, alice, make_pdf(["one"]), name="one.pdf")
        await upload(db_client, alice, make_pdf(["two"]), name="two.pdf")
        await upload(db_client, bob, make_pdf(["bob"]), name="bob.pdf")

        names = [
            d["filename"] for d in (await db_client.get("/api/v1/documents", headers=alice)).json()
        ]
        assert names == ["two.pdf", "one.pdf"]
        bob_names = [
            d["filename"] for d in (await db_client.get("/api/v1/documents", headers=bob)).json()
        ]
        assert bob_names == ["bob.pdf"]

    async def test_list_pagination(self, db_client: AsyncClient, make_pdf: MakePdf) -> None:
        headers = await auth(db_client)
        for i in range(3):
            await upload(db_client, headers, make_pdf([f"doc {i}"]), name=f"{i}.pdf")
        page = await db_client.get("/api/v1/documents?limit=1&offset=1", headers=headers)
        assert [d["filename"] for d in page.json()] == ["1.pdf"]
        assert (
            await db_client.get("/api/v1/documents?limit=0", headers=headers)
        ).status_code == 422

    async def test_other_users_document_is_not_found(
        self, db_client: AsyncClient, make_pdf: MakePdf
    ) -> None:
        alice = await auth(db_client)
        bob = await auth(db_client, "bob@example.com")
        doc_id = (await upload(db_client, alice, make_pdf(["secret"]))).json()["id"]

        for method, path in [
            ("get", f"/api/v1/documents/{doc_id}"),
            ("delete", f"/api/v1/documents/{doc_id}"),
            ("post", f"/api/v1/documents/{doc_id}/retry"),
        ]:
            res = await getattr(db_client, method)(path, headers=bob)
            assert res.status_code == 404, path
            assert res.json()["error"]["code"] == "document_not_found"

        still = await db_client.get(f"/api/v1/documents/{doc_id}", headers=alice)
        assert still.status_code == 200

    async def test_invalid_id_is_not_found(self, db_client: AsyncClient) -> None:
        headers = await auth(db_client)
        res = await db_client.get("/api/v1/documents/not-an-id", headers=headers)
        assert res.status_code == 404

    async def test_delete_removes_record_file_and_vectors(
        self,
        db_client: AsyncClient,
        app: FastAPI,
        settings: Settings,
        make_pdf: MakePdf,
    ) -> None:
        headers = await auth(db_client)
        doc_id = (await upload(db_client, headers, make_pdf([LONG_TEXT]))).json()["id"]
        doc = await Document.find_one()
        assert doc is not None
        stored = Path(doc.storage_path)
        assert stored.exists()
        assert count_document_vectors(app.state.qdrant, settings, doc_id) > 0

        res = await db_client.delete(f"/api/v1/documents/{doc_id}", headers=headers)
        assert res.status_code == 204
        assert not stored.exists()
        assert count_document_vectors(app.state.qdrant, settings, doc_id) == 0
        assert (
            await db_client.get(f"/api/v1/documents/{doc_id}", headers=headers)
        ).status_code == 404


@pytest.mark.parametrize("status", list(DocumentStatus))
def test_status_values_are_lowercase(status: DocumentStatus) -> None:
    assert status.value == status.value.lower()


async def test_unpersisted_document_has_no_uid(db_name: str) -> None:
    doc = Document(user_id=PydanticObjectId(), filename="a", size_bytes=1, storage_path="x")
    with pytest.raises(RuntimeError, match="not persisted"):
        _ = doc.uid
