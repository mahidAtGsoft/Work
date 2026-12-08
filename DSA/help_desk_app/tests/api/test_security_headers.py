"""CORS allowlist behavior."""
from dataclasses import replace

import pytest
from httpx import ASGITransport, AsyncClient

from app.main import create_app
from tests.fakes import FakePool

ALLOWED = "http://localhost:3000"


async def _preflight(settings, origin):
    app = create_app(settings, pool=FakePool())
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        return await c.options(
            "/tickets",
            headers={"Origin": origin, "Access-Control-Request-Method": "GET", "Access-Control-Request-Headers": "Authorization"},
        )


async def test_allowed_origin_passes_preflight(settings):
    r = await _preflight(replace(settings, cors_origins=(ALLOWED,)), ALLOWED)
    assert r.status_code == 200
    assert r.headers["access-control-allow-origin"] == ALLOWED
    assert "access-control-allow-credentials" not in r.headers


async def test_other_origin_is_refused(settings):
    r = await _preflight(replace(settings, cors_origins=(ALLOWED,)), "http://evil.example")
    assert "access-control-allow-origin" not in r.headers


async def test_no_cross_origin_access_by_default(settings):
    r = await _preflight(settings, ALLOWED)
    assert "access-control-allow-origin" not in r.headers


def test_wildcard_origin_is_rejected_at_startup(settings):
    with pytest.raises(RuntimeError):
        create_app(replace(settings, cors_origins=("*",)))


# ---- rate limiting ---------------------------------------------------------------------------

@pytest.mark.parametrize("path", ["/auth/login", "/auth/signup"])
async def test_auth_routes_return_429_after_the_limit(settings, path):
    app = create_app(replace(settings, auth_rate_limit=3), pool=FakePool())
    async with app.router.lifespan_context(app):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
            # empty bodies fail validation (422) but still count as attempts
            codes = [(await c.post(path, json={})).status_code for _ in range(3)]
            blocked = await c.post(path, json={})
    assert codes == [422, 422, 422]
    assert blocked.status_code == 429
    assert int(blocked.headers["retry-after"]) > 0


async def test_health_needs_no_auth(settings):
    app = create_app(settings, pool=FakePool())
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        r = await c.get("/health")
    assert r.status_code == 200 and r.json() == {"status": "ok"}
