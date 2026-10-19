import asyncio
import logging
from collections.abc import Callable
from typing import Any

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from app.api.v1 import health
from app.core.config import Settings
from app.models import Message, User
from tests.fakes import FakeReranker
from tests.helpers import auth, parse_sse, upload

MakePdf = Callable[[list[str]], bytes]


async def login(c: AsyncClient, password: str = "wrong-password") -> Any:
    return await c.post("/api/v1/auth/login", json={"email": "x@example.com", "password": password})


async def new_conv(c: AsyncClient, headers: dict[str, str]) -> str:
    return str((await c.post("/api/v1/conversations", headers=headers, json={})).json()["id"])


async def ask(c: AsyncClient, headers: dict[str, str], conv_id: str, text: str = "hi") -> Any:
    return await c.post(
        f"/api/v1/conversations/{conv_id}/messages", headers=headers, json={"content": text}
    )


class TestRateLimiting:
    async def test_auth_endpoints_are_limited_per_client(
        self, db_client: AsyncClient, settings: Settings, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(settings, "rate_limit_auth_per_minute", 3)
        statuses = [(await login(db_client)).status_code for _ in range(4)]
        assert statuses == [401, 401, 401, 429]

        blocked = await login(db_client)
        assert blocked.json()["error"]["code"] == "rate_limited"
        assert int(blocked.headers["retry-after"]) >= 1
        # Other routes and other limit scopes are unaffected.
        assert (await db_client.get("/api/v1/health")).status_code == 200

    async def test_register_and_refresh_share_the_auth_budget(
        self, db_client: AsyncClient, settings: Settings, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(settings, "rate_limit_auth_per_minute", 2)
        await db_client.post("/api/v1/auth/refresh")
        await db_client.post("/api/v1/auth/refresh")
        res = await db_client.post(
            "/api/v1/auth/register", json={"email": "a@example.com", "password": "password-123"}
        )
        assert res.status_code == 429

    async def test_logout_and_me_are_not_limited(
        self, db_client: AsyncClient, settings: Settings, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(settings, "rate_limit_auth_per_minute", 1)
        for _ in range(3):
            assert (await db_client.post("/api/v1/auth/logout")).status_code == 204

    async def test_can_be_disabled(
        self, db_client: AsyncClient, settings: Settings, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(settings, "rate_limit_auth_per_minute", 1)
        monkeypatch.setattr(settings, "rate_limit_enabled", False)
        assert {(await login(db_client)).status_code for _ in range(5)} == {401}

    async def test_chat_is_limited_per_user(
        self, db_client: AsyncClient, settings: Settings, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(settings, "rate_limit_chat_per_minute", 2)
        alice = await auth(db_client)
        bob = await auth(db_client, "bob@example.com")
        a_conv, b_conv = await new_conv(db_client, alice), await new_conv(db_client, bob)

        assert [(await ask(db_client, alice, a_conv)).status_code for _ in range(3)] == [
            200,
            200,
            429,
        ]
        assert (await ask(db_client, bob, b_conv)).status_code == 200

    async def test_blocked_chat_request_saves_nothing(
        self, db_client: AsyncClient, settings: Settings, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(settings, "rate_limit_chat_per_minute", 1)
        headers = await auth(db_client)
        conv = await new_conv(db_client, headers)
        await ask(db_client, headers, conv)
        before = await Message.find_all().count()
        assert (await ask(db_client, headers, conv)).status_code == 429
        assert await Message.find_all().count() == before

    async def test_chat_requires_auth_before_limiting(self, db_client: AsyncClient) -> None:
        res = await db_client.post("/api/v1/conversations/abc/messages", json={"content": "hi"})
        assert res.status_code == 401

    async def test_uploads_are_limited_per_user(
        self,
        db_client: AsyncClient,
        settings: Settings,
        make_pdf: MakePdf,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        monkeypatch.setattr(settings, "rate_limit_upload_per_minute", 1)
        headers = await auth(db_client)
        assert (await upload(db_client, headers, make_pdf(["one"]))).status_code == 202
        assert (await upload(db_client, headers, make_pdf(["two"]))).status_code == 429


class TestHeadersAndCors:
    async def test_security_headers_on_every_response(self, db_client: AsyncClient) -> None:
        for path in ("/api/v1/health", "/no-such-route"):
            res = await db_client.get(path)
            assert res.headers["x-content-type-options"] == "nosniff"
            assert res.headers["x-frame-options"] == "DENY"
            assert res.headers["referrer-policy"] == "no-referrer"
            assert res.headers["cache-control"] == "no-store"

    async def test_streaming_keeps_its_own_cache_control(self, db_client: AsyncClient) -> None:
        headers = await auth(db_client)
        res = await ask(db_client, headers, await new_conv(db_client, headers))
        assert res.headers["cache-control"] == "no-cache"
        assert res.headers["x-content-type-options"] == "nosniff"

    async def test_cors_allows_the_app_headers_only(self, db_client: AsyncClient) -> None:
        ok = await db_client.options(
            "/api/v1/conversations",
            headers={
                "origin": "http://localhost:3000",
                "access-control-request-method": "POST",
                "access-control-request-headers": "authorization,content-type",
            },
        )
        assert ok.status_code == 200
        assert ok.headers["access-control-allow-credentials"] == "true"

        bad_header = await db_client.options(
            "/api/v1/conversations",
            headers={
                "origin": "http://localhost:3000",
                "access-control-request-method": "POST",
                "access-control-request-headers": "x-custom",
            },
        )
        assert bad_header.status_code == 400

        bad_method = await db_client.options(
            "/api/v1/conversations",
            headers={
                "origin": "http://localhost:3000",
                "access-control-request-method": "PUT",
            },
        )
        assert bad_method.status_code == 400

    async def test_cors_rejects_unknown_origins(self, db_client: AsyncClient) -> None:
        res = await db_client.options(
            "/api/v1/conversations",
            headers={"origin": "http://evil.test", "access-control-request-method": "POST"},
        )
        assert "access-control-allow-origin" not in res.headers


class TestReadiness:
    async def test_ok_when_dependencies_answer(self, db_client: AsyncClient) -> None:
        res = await db_client.get("/api/v1/health/ready")
        assert res.status_code == 200
        assert res.json() == {"status": "ok", "checks": {"mongodb": "ok", "qdrant": "ok"}}

    async def test_degraded_without_a_vector_store(
        self, db_client: AsyncClient, app: FastAPI
    ) -> None:
        app.state.qdrant = None
        res = await db_client.get("/api/v1/health/ready")
        assert res.status_code == 503
        assert res.json()["checks"] == {"mongodb": "ok", "qdrant": "unavailable"}

    async def test_degraded_when_qdrant_errors(self, db_client: AsyncClient, app: FastAPI) -> None:
        class Broken:
            def get_collections(self) -> None:
                raise RuntimeError("down")

        app.state.qdrant = Broken()
        res = await db_client.get("/api/v1/health/ready")
        assert res.status_code == 503
        assert res.json()["status"] == "degraded"

    async def test_degraded_when_mongodb_errors(
        self, db_client: AsyncClient, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        def boom() -> None:
            raise RuntimeError("no mongo")

        monkeypatch.setattr(User, "get_pymongo_collection", boom)
        res = await db_client.get("/api/v1/health/ready")
        assert res.status_code == 503
        assert res.json()["checks"]["mongodb"] == "unavailable"

    async def test_slow_dependencies_time_out(
        self, db_client: AsyncClient, app: FastAPI, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        class Slow:
            def get_collections(self) -> None:
                import time

                time.sleep(0.5)

        monkeypatch.setattr(health, "CHECK_TIMEOUT_SECONDS", 0.05)
        app.state.qdrant = Slow()
        res = await db_client.get("/api/v1/health/ready")
        assert res.json()["checks"]["qdrant"] == "unavailable"
        await asyncio.sleep(0.6)  # let the abandoned worker thread finish


class TestObservability:
    async def test_requests_are_logged_with_timing(
        self, db_client: AsyncClient, caplog: pytest.LogCaptureFixture
    ) -> None:
        caplog.set_level(logging.INFO)
        await db_client.get("/api/v1/health", headers={"x-request-id": "req-42"})
        record = next(r for r in caplog.records if r.getMessage() == "request completed")
        assert record.http_method == "GET"  # type: ignore[attr-defined]
        assert record.http_path == "/api/v1/health"  # type: ignore[attr-defined]
        assert record.http_status == 200  # type: ignore[attr-defined]
        assert record.duration_ms >= 0  # type: ignore[attr-defined]

    async def test_answers_log_retrieval_and_token_stats(
        self,
        db_client: AsyncClient,
        make_pdf: MakePdf,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        caplog.set_level(logging.INFO)
        headers = await auth(db_client)
        await upload(db_client, headers, make_pdf(["zebra stripes camouflage"]))
        await ask(db_client, headers, await new_conv(db_client, headers), "zebra")
        record = next(r for r in caplog.records if r.getMessage() == "answer generated")
        assert record.chunks == 1  # type: ignore[attr-defined]
        assert record.search_mode == "hybrid"  # type: ignore[attr-defined]
        assert record.reranked is False  # type: ignore[attr-defined]
        assert record.input_tokens == 10  # type: ignore[attr-defined]
        assert record.retrieval_ms <= record.total_ms  # type: ignore[attr-defined]

    async def test_unhandled_errors_return_a_generic_500(
        self, app: FastAPI, caplog: pytest.LogCaptureFixture
    ) -> None:
        async def boom() -> None:
            raise RuntimeError("secret internal detail")

        app.add_api_route("/boom", boom)
        transport = ASGITransport(app=app, raise_app_exceptions=False)
        async with AsyncClient(transport=transport, base_url="http://test") as c:
            res = await c.get("/boom")
        assert res.status_code == 500
        assert res.json() == {
            "error": {"code": "internal_error", "message": "Internal server error"}
        }
        assert "secret internal detail" not in res.text
        assert any("Unhandled error" in r.getMessage() for r in caplog.records)


class TestReranking:
    async def _setup(self, c: AsyncClient, make_pdf: MakePdf) -> tuple[dict[str, str], str]:
        headers = await auth(c)
        await upload(c, headers, make_pdf(["apple orchard harvest"]), name="apple.pdf")
        await upload(c, headers, make_pdf(["zebra stripes camouflage BEST"]), name="zebra.pdf")
        return headers, await new_conv(c, headers)

    async def test_reranker_reorders_the_sources(
        self, db_client: AsyncClient, app: FastAPI, make_pdf: MakePdf
    ) -> None:
        headers, conv = await self._setup(db_client, make_pdf)

        plain = dict(parse_sse((await ask(db_client, headers, conv, "apple")).text))
        assert plain["citations"]["citations"][0]["filename"] == "apple.pdf"

        reranker = FakeReranker("BEST")
        app.state.reranker = reranker
        ranked = dict(parse_sse((await ask(db_client, headers, conv, "apple")).text))
        assert ranked["citations"]["citations"][0]["filename"] == "zebra.pdf"
        assert reranker.calls

    async def test_reranker_still_returns_at_most_top_k(
        self,
        db_client: AsyncClient,
        app: FastAPI,
        settings: Settings,
        make_pdf: MakePdf,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        monkeypatch.setattr(settings, "retrieval_top_k", 1)
        headers, conv = await self._setup(db_client, make_pdf)
        app.state.reranker = FakeReranker("BEST")
        events = dict(parse_sse((await ask(db_client, headers, conv, "apple")).text))
        cited = events["citations"]["citations"]
        assert [c["filename"] for c in cited] == ["zebra.pdf"]
