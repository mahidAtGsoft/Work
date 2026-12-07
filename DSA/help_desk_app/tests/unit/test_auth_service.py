"""AuthService with in-memory fakes for the pool and repositories (no database)."""
from datetime import datetime, timedelta, timezone

import pytest

from app.core import security
from app.core.errors import EmailAlreadyRegistered, InvalidCredentials, InvalidToken
from app.services.auth_service import AuthService
from tests.fakes import FakePool, FakeTokens, FakeUsers


@pytest.fixture
def users():
    return FakeUsers()


@pytest.fixture
def tokens():
    return FakeTokens()


@pytest.fixture
def svc(settings, users, tokens):
    return AuthService(FakePool(), settings, users=users, tokens=tokens)


async def test_signup_hashes_password_and_forces_member_role(svc, users):
    await svc.signup("  Alice@Example.com ", "supersecret1")
    stored = users.rows[1]
    assert stored["email"] == "alice@example.com"
    assert stored["role"] == "member"
    assert stored["password_hash"] != "supersecret1"
    assert security.verify_password("supersecret1", stored["password_hash"])


async def test_duplicate_signup_rejected_case_insensitively(svc):
    await svc.signup("a@example.com", "supersecret1")
    with pytest.raises(EmailAlreadyRegistered):
        await svc.signup("A@example.com", "supersecret1")


async def test_login_success_returns_working_tokens(svc):
    await svc.signup("a@example.com", "supersecret1")
    pair = await svc.login("a@example.com", "supersecret1")
    user = await svc.authenticate(pair.access_token)
    assert user.email == "a@example.com" and user.role == "member"


async def test_login_wrong_password_and_unknown_email_look_identical(svc):
    await svc.signup("a@example.com", "supersecret1")
    with pytest.raises(InvalidCredentials) as wrong_pw:
        await svc.login("a@example.com", "nope")
    with pytest.raises(InvalidCredentials) as no_user:
        await svc.login("ghost@example.com", "nope")
    assert type(wrong_pw.value) is type(no_user.value) and str(wrong_pw.value) == str(no_user.value)


async def test_disabled_user_cannot_login_or_use_existing_token(svc, users):
    await svc.signup("a@example.com", "supersecret1")
    pair = await svc.login("a@example.com", "supersecret1")
    users.rows[1]["is_active"] = False
    with pytest.raises(InvalidCredentials):
        await svc.login("a@example.com", "supersecret1")
    with pytest.raises(InvalidToken):
        await svc.authenticate(pair.access_token)


async def test_refresh_rotates_and_old_token_stops_working(svc):
    await svc.signup("a@example.com", "supersecret1")
    first = await svc.login("a@example.com", "supersecret1")
    second = await svc.refresh(first.refresh_token)
    assert second.refresh_token != first.refresh_token
    with pytest.raises(InvalidToken):
        await svc.refresh(first.refresh_token)


async def test_refresh_token_reuse_revokes_the_whole_family(svc):
    await svc.signup("a@example.com", "supersecret1")
    first = await svc.login("a@example.com", "supersecret1")
    second = await svc.refresh(first.refresh_token)
    with pytest.raises(InvalidToken):
        await svc.refresh(first.refresh_token)  # replayed stolen token
    with pytest.raises(InvalidToken):
        await svc.refresh(second.refresh_token)  # legit holder is logged out too


async def test_expired_or_unknown_refresh_token_rejected(svc, tokens):
    await svc.signup("a@example.com", "supersecret1")
    pair = await svc.login("a@example.com", "supersecret1")
    tokens.rows[security.hash_refresh_token(pair.refresh_token)]["expires_at"] = datetime.now(timezone.utc) - timedelta(seconds=1)
    with pytest.raises(InvalidToken):
        await svc.refresh(pair.refresh_token)
    with pytest.raises(InvalidToken):
        await svc.refresh("never-issued")


async def test_logout_revokes_refresh_token_and_is_idempotent(svc):
    await svc.signup("a@example.com", "supersecret1")
    pair = await svc.login("a@example.com", "supersecret1")
    await svc.logout(pair.refresh_token)
    await svc.logout(pair.refresh_token)
    await svc.logout("never-issued")
    with pytest.raises(InvalidToken):
        await svc.refresh(pair.refresh_token)


async def test_authenticate_rejects_garbage(svc):
    with pytest.raises(InvalidToken):
        await svc.authenticate("not.a.jwt")
