from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from httpx import AsyncClient

from app.core.config import Settings
from app.core.security import create_access_token, hash_token
from app.models import RefreshToken, User

EMAIL = "Alice@Example.com"
PASSWORD = "s3cret-passw0rd"


async def register(c: AsyncClient, email: str = EMAIL, password: str = PASSWORD) -> Any:
    return await c.post("/api/v1/auth/register", json={"email": email, "password": password})


async def login(c: AsyncClient, email: str = EMAIL, password: str = PASSWORD) -> Any:
    return await c.post("/api/v1/auth/login", json={"email": email, "password": password})


async def logged_in(c: AsyncClient) -> str:
    await register(c)
    res = await login(c)
    assert res.status_code == 200
    return str(res.json()["access_token"])


class TestRegister:
    async def test_creates_user_without_leaking_password(self, db_client: AsyncClient) -> None:
        res = await register(db_client)
        assert res.status_code == 201
        body = res.json()
        assert body["email"] == "alice@example.com"
        assert "password" not in body
        assert "password_hash" not in body
        stored = await User.find_one(User.email == "alice@example.com")
        assert stored is not None
        assert stored.password_hash != PASSWORD

    async def test_duplicate_email_conflicts_case_insensitively(
        self, db_client: AsyncClient
    ) -> None:
        await register(db_client)
        res = await register(db_client, email="ALICE@example.com")
        assert res.status_code == 409
        assert res.json()["error"]["code"] == "email_taken"

    async def test_rejects_invalid_email(self, db_client: AsyncClient) -> None:
        res = await register(db_client, email="not-an-email")
        assert res.status_code == 422
        assert res.json()["error"]["code"] == "validation_error"

    async def test_rejects_short_password_without_echoing_it(self, db_client: AsyncClient) -> None:
        res = await register(db_client, password="short")
        assert res.status_code == 422
        assert "short" not in res.text.replace("too short", "")


class TestLogin:
    async def test_success_returns_token_and_httponly_cookie(self, db_client: AsyncClient) -> None:
        await register(db_client)
        res = await login(db_client, email="alice@example.com")
        assert res.status_code == 200
        body = res.json()
        assert body["token_type"] == "bearer"
        assert body["expires_in"] == 15 * 60
        cookie = res.headers["set-cookie"].lower()
        assert "refresh_token=" in cookie
        assert "httponly" in cookie
        assert "samesite=lax" in cookie
        assert "path=/api/v1/auth" in cookie

    async def test_stores_only_hashed_refresh_token(self, db_client: AsyncClient) -> None:
        await register(db_client)
        await login(db_client)
        raw = db_client.cookies["refresh_token"]
        stored = await RefreshToken.find_one(RefreshToken.token_hash == hash_token(raw))
        assert stored is not None
        assert await RefreshToken.find_one(RefreshToken.token_hash == raw) is None

    async def test_wrong_password(self, db_client: AsyncClient) -> None:
        await register(db_client)
        res = await login(db_client, password="wrong-password")
        assert res.status_code == 401
        assert res.json()["error"]["code"] == "invalid_credentials"

    async def test_unknown_user_same_error_as_wrong_password(self, db_client: AsyncClient) -> None:
        await register(db_client)
        unknown = await login(db_client, email="nobody@example.com")
        wrong = await login(db_client, password="wrong-password")
        assert unknown.status_code == wrong.status_code == 401
        assert unknown.json() == wrong.json()


class TestMe:
    async def test_returns_current_user(self, db_client: AsyncClient) -> None:
        token = await logged_in(db_client)
        res = await db_client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})
        assert res.status_code == 200
        assert res.json()["email"] == "alice@example.com"

    async def test_requires_token(self, db_client: AsyncClient) -> None:
        res = await db_client.get("/api/v1/auth/me")
        assert res.status_code == 401
        assert res.headers["www-authenticate"] == "Bearer"
        assert res.json()["error"]["code"] == "unauthorized"

    async def test_rejects_garbage_token(self, db_client: AsyncClient) -> None:
        res = await db_client.get("/api/v1/auth/me", headers={"Authorization": "Bearer nope"})
        assert res.status_code == 401

    async def test_rejects_non_object_id_subject(
        self, db_client: AsyncClient, settings: Settings
    ) -> None:
        token = create_access_token("not-an-object-id", settings)
        res = await db_client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})
        assert res.status_code == 401

    async def test_rejects_token_of_deleted_user(self, db_client: AsyncClient) -> None:
        token = await logged_in(db_client)
        user = await User.find_one(User.email == "alice@example.com")
        assert user is not None
        await user.delete()
        res = await db_client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})
        assert res.status_code == 401


class TestRefresh:
    async def test_rotates_token(self, db_client: AsyncClient) -> None:
        await logged_in(db_client)
        old = db_client.cookies["refresh_token"]
        res = await db_client.post("/api/v1/auth/refresh")
        assert res.status_code == 200
        assert res.json()["access_token"]
        assert db_client.cookies["refresh_token"] != old

    async def test_requires_cookie(self, db_client: AsyncClient) -> None:
        res = await db_client.post("/api/v1/auth/refresh")
        assert res.status_code == 401
        assert res.json()["error"]["code"] == "invalid_refresh_token"

    async def test_unknown_token(self, db_client: AsyncClient) -> None:
        db_client.cookies.set("refresh_token", "bogus", path="/api/v1/auth")
        res = await db_client.post("/api/v1/auth/refresh")
        assert res.status_code == 401

    async def test_reuse_revokes_whole_family(self, db_client: AsyncClient) -> None:
        await logged_in(db_client)
        stolen = db_client.cookies["refresh_token"]
        assert (await db_client.post("/api/v1/auth/refresh")).status_code == 200
        legit_new = db_client.cookies["refresh_token"]

        db_client.cookies.set("refresh_token", stolen, path="/api/v1/auth")
        assert (await db_client.post("/api/v1/auth/refresh")).status_code == 401

        db_client.cookies.set("refresh_token", legit_new, path="/api/v1/auth")
        assert (await db_client.post("/api/v1/auth/refresh")).status_code == 401

    async def test_expired_token(self, db_client: AsyncClient) -> None:
        await logged_in(db_client)
        raw = db_client.cookies["refresh_token"]
        stored = await RefreshToken.find_one(RefreshToken.token_hash == hash_token(raw))
        assert stored is not None
        stored.expires_at = datetime.now(UTC) - timedelta(seconds=1)
        await stored.save()
        res = await db_client.post("/api/v1/auth/refresh")
        assert res.status_code == 401

    async def test_deleted_user(self, db_client: AsyncClient) -> None:
        await logged_in(db_client)
        user = await User.find_one(User.email == "alice@example.com")
        assert user is not None
        await user.delete()
        res = await db_client.post("/api/v1/auth/refresh")
        assert res.status_code == 401


class TestLogout:
    async def test_revokes_token_and_clears_cookie(self, db_client: AsyncClient) -> None:
        await logged_in(db_client)
        raw = db_client.cookies["refresh_token"]
        res = await db_client.post("/api/v1/auth/logout")
        assert res.status_code == 204
        assert "refresh_token" not in db_client.cookies

        db_client.cookies.set("refresh_token", raw, path="/api/v1/auth")
        assert (await db_client.post("/api/v1/auth/refresh")).status_code == 401

    async def test_is_idempotent_without_cookie(self, db_client: AsyncClient) -> None:
        res = await db_client.post("/api/v1/auth/logout")
        assert res.status_code == 204


async def test_unpersisted_user_has_no_uid(db_client: AsyncClient) -> None:
    with pytest.raises(RuntimeError, match="not persisted"):
        _ = User(email="x@example.com", password_hash="h").uid


@pytest.mark.parametrize("method", ["get", "post"])
async def test_unknown_route_uses_error_shape(db_client: AsyncClient, method: str) -> None:
    res = await getattr(db_client, method)("/api/v1/auth/nope")
    assert res.status_code in (404, 405)
    assert "code" in res.json()["error"]
