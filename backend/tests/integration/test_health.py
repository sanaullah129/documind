from httpx import AsyncClient


async def test_health_ok(client: AsyncClient) -> None:
    res = await client.get("/api/v1/health")
    assert res.status_code == 200
    body = res.json()
    assert body["status"] == "ok"
    assert body["env"] == "test"
    assert body["azure_configured"] is False


async def test_request_id_generated(client: AsyncClient) -> None:
    res = await client.get("/api/v1/health")
    assert len(res.headers["x-request-id"]) == 32


async def test_request_id_echoed(client: AsyncClient) -> None:
    res = await client.get("/api/v1/health", headers={"x-request-id": "req-1"})
    assert res.headers["x-request-id"] == "req-1"


async def test_cors_preflight_allowed_origin(client: AsyncClient) -> None:
    res = await client.options(
        "/api/v1/health",
        headers={
            "origin": "http://localhost:3000",
            "access-control-request-method": "GET",
        },
    )
    assert res.headers["access-control-allow-origin"] == "http://localhost:3000"


async def test_unknown_route_404(client: AsyncClient) -> None:
    res = await client.get("/nope")
    assert res.status_code == 404
