import asyncio
from collections.abc import Awaitable, Callable
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Request, Response, status
from pydantic import BaseModel

from app.core.config import Settings, get_settings
from app.models import User

router = APIRouter(tags=["health"])

CHECK_TIMEOUT_SECONDS = 3.0

CheckResult = Literal["ok", "unavailable"]


class HealthResponse(BaseModel):
    status: str
    app: str
    env: str
    azure_configured: bool


class ReadyResponse(BaseModel):
    status: Literal["ok", "degraded"]
    checks: dict[str, CheckResult]


@router.get("/health", response_model=HealthResponse)
async def health(settings: Annotated[Settings, Depends(get_settings)]) -> HealthResponse:
    return HealthResponse(
        status="ok",
        app=settings.app_name,
        env=settings.app_env,
        azure_configured=settings.azure_configured,
    )


async def _check(probe: Callable[[], Awaitable[Any]]) -> CheckResult:
    try:
        await asyncio.wait_for(probe(), CHECK_TIMEOUT_SECONDS)
    except Exception:
        return "unavailable"
    return "ok"


@router.get("/health/ready", response_model=ReadyResponse)
async def ready(request: Request, response: Response) -> ReadyResponse:
    """Dependency check for orchestrators: 503 until MongoDB and Qdrant both answer."""
    qdrant = request.app.state.qdrant
    checks: dict[str, CheckResult] = {
        "mongodb": await _check(lambda: User.get_pymongo_collection().database.command("ping")),
        "qdrant": (
            "unavailable"
            if qdrant is None
            else await _check(lambda: asyncio.to_thread(qdrant.get_collections))
        ),
    }
    healthy = all(v == "ok" for v in checks.values())
    if not healthy:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return ReadyResponse(status="ok" if healthy else "degraded", checks=checks)
