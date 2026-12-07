import pytest

from app.core.config import Settings


@pytest.fixture
def settings() -> Settings:
    return Settings(jwt_secret="test-secret-test-secret-test-secret-123", access_token_minutes=15, refresh_token_days=7)
