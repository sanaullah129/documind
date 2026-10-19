from typing import Annotated

from fastapi import APIRouter, Cookie, Depends, Response, status

from app.api.deps import CurrentUser
from app.api.rate_limit import limit_by_ip
from app.core.config import Settings, get_settings
from app.core.errors import AppError
from app.core.security import create_access_token
from app.models import User
from app.schemas.auth import LoginRequest, RegisterRequest, TokenResponse, UserResponse
from app.services import auth_service

router = APIRouter(prefix="/auth", tags=["auth"])

_COOKIE_PATH = "/api/v1/auth"
REFRESH_COOKIE = "refresh_token"

SettingsDep = Annotated[Settings, Depends(get_settings)]
AUTH_LIMIT = Depends(limit_by_ip("auth", "rate_limit_auth_per_minute"))


def _user_response(user: User) -> UserResponse:
    return UserResponse(id=str(user.id), email=user.email, created_at=user.created_at)


def _set_refresh_cookie(response: Response, token: str, settings: Settings) -> None:
    response.set_cookie(
        REFRESH_COOKIE,
        token,
        max_age=settings.refresh_token_ttl_days * 86400,
        httponly=True,
        secure=settings.cookie_secure,
        samesite="lax",
        path=_COOKIE_PATH,
    )


def _token_response(user: User, settings: Settings) -> TokenResponse:
    return TokenResponse(
        access_token=create_access_token(str(user.id), settings),
        expires_in=settings.access_token_ttl_min * 60,
    )


@router.post(
    "/register",
    response_model=UserResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[AUTH_LIMIT],
)
async def register(body: RegisterRequest) -> UserResponse:
    return _user_response(await auth_service.register_user(body.email, body.password))


@router.post("/login", response_model=TokenResponse, dependencies=[AUTH_LIMIT])
async def login(body: LoginRequest, response: Response, settings: SettingsDep) -> TokenResponse:
    user = await auth_service.authenticate(body.email, body.password)
    refresh = await auth_service.issue_refresh_token(user.uid, settings)
    _set_refresh_cookie(response, refresh, settings)
    return _token_response(user, settings)


@router.post("/refresh", response_model=TokenResponse, dependencies=[AUTH_LIMIT])
async def refresh(
    response: Response,
    settings: SettingsDep,
    refresh_token: Annotated[str | None, Cookie(alias=REFRESH_COOKIE)] = None,
) -> TokenResponse:
    if not refresh_token:
        raise AppError(401, "invalid_refresh_token", "Invalid or expired refresh token")
    user, new_token = await auth_service.rotate_refresh_token(refresh_token, settings)
    _set_refresh_cookie(response, new_token, settings)
    return _token_response(user, settings)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout(
    response: Response,
    refresh_token: Annotated[str | None, Cookie(alias=REFRESH_COOKIE)] = None,
) -> None:
    if refresh_token:
        await auth_service.revoke_refresh_token(refresh_token)
    response.delete_cookie(REFRESH_COOKIE, path=_COOKIE_PATH)


@router.get("/me", response_model=UserResponse)
async def me(user: CurrentUser) -> UserResponse:
    return _user_response(user)
