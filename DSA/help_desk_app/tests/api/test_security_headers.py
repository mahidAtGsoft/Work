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
