from datetime import UTC, datetime, timedelta

import jwt
import pytest

from app.core.config import Settings
from app.core.security import (
    DUMMY_HASH,
    create_access_token,
    decode_access_token,
    generate_refresh_token,
    hash_password,
    hash_token,
    verify_password,
)


def test_password_hash_roundtrip() -> None:
    h = hash_password("correct horse")
    assert h != "correct horse"
    assert verify_password("correct horse", h)
    assert not verify_password("wrong", h)


def test_password_hashes_are_salted() -> None:
    assert hash_password("same") != hash_password("same")


def test_dummy_hash_never_matches_real_passwords() -> None:
    assert not verify_password("anything", DUMMY_HASH)


def test_access_token_roundtrip(settings: Settings) -> None:
    token = create_access_token("user-1", settings)
    assert decode_access_token(token, settings) == "user-1"


def test_access_token_expired(settings: Settings) -> None:
    secret = settings.jwt_secret.get_secret_value()
    past = datetime.now(UTC) - timedelta(minutes=1)
    token = jwt.encode({"sub": "u", "type": "access", "exp": past}, secret, algorithm="HS256")
    with pytest.raises(jwt.ExpiredSignatureError):
        decode_access_token(token, settings)


def test_access_token_wrong_signature(settings: Settings) -> None:
    other = Settings(_env_file=None, jwt_secret="x" * 40)
    token = create_access_token("u", other)
    with pytest.raises(jwt.InvalidSignatureError):
        decode_access_token(token, settings)


def test_access_token_wrong_type(settings: Settings) -> None:
    secret = settings.jwt_secret.get_secret_value()
    exp = datetime.now(UTC) + timedelta(minutes=5)
    token = jwt.encode({"sub": "u", "type": "refresh", "exp": exp}, secret, algorithm="HS256")
    with pytest.raises(jwt.InvalidTokenError):
        decode_access_token(token, settings)


def test_access_token_rejects_alg_none(settings: Settings) -> None:
    token = jwt.encode({"sub": "u", "type": "access"}, key="", algorithm="none")
    with pytest.raises(jwt.InvalidTokenError):
        decode_access_token(token, settings)


def test_refresh_tokens_are_unique_and_hashed() -> None:
    a, b = generate_refresh_token(), generate_refresh_token()
    assert a != b
    assert hash_token(a) == hash_token(a)
    assert hash_token(a) != a
    assert len(hash_token(a)) == 64
