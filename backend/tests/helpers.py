import json
from typing import Any

from httpx import AsyncClient

PASSWORD = "s3cret-passw0rd"


async def auth(c: AsyncClient, email: str = "alice@example.com") -> dict[str, str]:
    await c.post("/api/v1/auth/register", json={"email": email, "password": PASSWORD})
    res = await c.post("/api/v1/auth/login", json={"email": email, "password": PASSWORD})
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


async def upload(
    c: AsyncClient,
    headers: dict[str, str],
    content: bytes,
    *,
    name: str = "report.pdf",
    content_type: str = "application/pdf",
) -> Any:
    return await c.post(
        "/api/v1/documents", headers=headers, files={"file": (name, content, content_type)}
    )


def parse_sse(body: str, *, steps: bool = False) -> list[tuple[str, dict[str, Any]]]:
    events: list[tuple[str, dict[str, Any]]] = []
    for frame in filter(None, body.split("\n\n")):
        lines = dict(line.split(": ", 1) for line in frame.splitlines())
        if steps or lines["event"] != "step":
            events.append((lines["event"], json.loads(lines["data"])))
    return events
