import pytest
from app.bootstrap.deps import get_settings
from app.infrastructure.config.settings import Settings
from app.main import create_app
from fastapi.testclient import TestClient


@pytest.fixture
def settings() -> Settings:
    return Settings(max_webhook_secret="test-secret")


@pytest.fixture
def client(settings: Settings, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    get_settings.cache_clear()
    monkeypatch.setattr("app.bootstrap.deps.get_settings", lambda: settings)
    monkeypatch.setattr("app.api.routes.webhook.get_settings", lambda: settings)
    return TestClient(create_app())
