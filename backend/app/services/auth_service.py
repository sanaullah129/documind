import asyncio
from datetime import UTC, datetime, timedelta

from beanie import PydanticObjectId
from beanie.operators import Eq
from pymongo.errors import DuplicateKeyError
from pymongo.results import UpdateResult

from app.core.config import Settings
from app.core.errors import AppError
from app.core.security import (
    DUMMY_HASH,
    generate_refresh_token,
    hash_password,
    hash_token,
    verify_password,
)
from app.models import RefreshToken, User


def _invalid_credentials() -> AppError:
    return AppError(401, "invalid_credentials", "Invalid email or password")


def _invalid_refresh() -> AppError:
    return AppError(401, "invalid_refresh_token", "Invalid or expired refresh token")


async def register_user(email: str, password: str) -> User:
    password_hash = await asyncio.to_thread(hash_password, password)
    user = User(email=email.lower(), password_hash=password_hash)
    try:
        await user.insert()
    except DuplicateKeyError as exc:
        raise AppError(409, "email_taken", "Email is already registered") from exc
    return user


async def authenticate(email: str, password: str) -> User:
    user = await User.find_one(User.email == email.lower())
    # Always run one verification so response time is similar for unknown emails.
    valid = await asyncio.to_thread(
        verify_password, password, user.password_hash if user else DUMMY_HASH
    )
    if user is None or not valid:
        raise _invalid_credentials()
    return user


async def issue_refresh_token(user_id: PydanticObjectId, settings: Settings) -> str:
    raw = generate_refresh_token()
    await RefreshToken(
        user_id=user_id,
        token_hash=hash_token(raw),
        expires_at=datetime.now(UTC) + timedelta(days=settings.refresh_token_ttl_days),
    ).insert()
    return raw


async def revoke_all_for_user(user_id: PydanticObjectId) -> None:
    await RefreshToken.find(RefreshToken.user_id == user_id).update({"$set": {"revoked": True}})


async def rotate_refresh_token(raw: str, settings: Settings) -> tuple[User, str]:
    stored = await RefreshToken.find_one(RefreshToken.token_hash == hash_token(raw))
    if stored is None:
        raise _invalid_refresh()

    # Atomic claim: only one concurrent request can flip revoked from False to True.
    claim = await RefreshToken.find_one(
        RefreshToken.id == stored.id, Eq(RefreshToken.revoked, False)
    ).update({"$set": {"revoked": True}})
    if not isinstance(claim, UpdateResult) or claim.modified_count == 0:
        # A revoked token was presented again: treat it as theft and end all sessions.
        await revoke_all_for_user(stored.user_id)
        raise _invalid_refresh()

    if stored.expires_at <= datetime.now(UTC):
        raise _invalid_refresh()

    user = await User.get(stored.user_id)
    if user is None:
        raise _invalid_refresh()
    return user, await issue_refresh_token(stored.user_id, settings)


async def revoke_refresh_token(raw: str) -> None:
    await RefreshToken.find_one(RefreshToken.token_hash == hash_token(raw)).update(
        {"$set": {"revoked": True}}
    )
