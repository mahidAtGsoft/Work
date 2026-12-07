from datetime import datetime, timedelta, timezone
from dataclasses import replace

import jwt
import pytest

from app.core import security
from app.core.errors import InvalidToken


def test_password_hash_is_not_plaintext_and_verifies():
    h = security.hash_password("correct horse")
    assert "correct horse" not in h
    assert security.verify_password("correct horse", h)
    assert not security.verify_password("wrong", h)


def test_same_password_hashes_differently_due_to_salt():
    assert security.hash_password("pw12345678") != security.hash_password("pw12345678")


def test_verify_rejects_garbage_hash():
    assert not security.verify_password("x", "not-a-hash")


def test_access_token_roundtrip(settings):
    token = security.create_access_token(7, "admin", settings)
    claims = security.decode_access_token(token, settings)
    assert (claims.user_id, claims.role) == (7, "admin")


def test_expired_token_rejected(settings):
    expired = replace(settings, access_token_minutes=-1)
    token = security.create_access_token(1, "member", expired)
    with pytest.raises(InvalidToken):
        security.decode_access_token(token, settings)


def test_tampered_token_rejected(settings):
    token = security.create_access_token(1, "member", settings)
    head, payload, sig = token.split(".")
    with pytest.raises(InvalidToken):
        security.decode_access_token(f"{head}.{payload}x.{sig}", settings)


def test_token_signed_with_other_secret_rejected(settings):
    token = security.create_access_token(1, "member", replace(settings, jwt_secret="other-secret-other-secret-other-1"))
    with pytest.raises(InvalidToken):
        security.decode_access_token(token, settings)


def test_unsigned_alg_none_token_rejected(settings):
    forged = jwt.encode(
        {"sub": "1", "role": "admin", "type": "access", "exp": datetime.now(timezone.utc) + timedelta(minutes=5)},
        key=None,
        algorithm="none",
    )
    with pytest.raises(InvalidToken):
        security.decode_access_token(forged, settings)


def test_non_access_token_type_rejected(settings):
    token = jwt.encode(
        {"sub": "1", "role": "member", "type": "refresh", "exp": datetime.now(timezone.utc) + timedelta(minutes=5)},
        settings.jwt_secret,
        algorithm=settings.jwt_algorithm,
    )
    with pytest.raises(InvalidToken):
        security.decode_access_token(token, settings)


def test_missing_secret_fails_loudly(settings):
    with pytest.raises(RuntimeError):
        security.create_access_token(1, "member", replace(settings, jwt_secret=""))


def test_refresh_tokens_are_random_and_hashed_deterministically():
    a, b = security.generate_refresh_token(), security.generate_refresh_token()
    assert a != b
    assert security.hash_refresh_token(a) == security.hash_refresh_token(a)
    assert security.hash_refresh_token(a) != a
