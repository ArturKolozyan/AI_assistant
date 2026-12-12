import pytest
from app.bootstrap.deps import get_settings
from app.infrastructure.config.settings import Settings
from app.main import create_app
from fastapi.testclient import TestClient


def _client(monkeypatch: pytest.MonkeyPatch, secret: str = "test-secret") -> TestClient:
    settings = Settings(max_webhook_secret=secret)
    get_settings.cache_clear()
    monkeypatch.setattr("app.bootstrap.deps.get_settings", lambda: settings)
    monkeypatch.setattr("app.api.routes.webhook.get_settings", lambda: settings)
    return TestClient(create_app())


def test_webhook_rejects_empty_secret(monkeypatch: pytest.MonkeyPatch) -> None:
    response = _client(monkeypatch, secret="").post("/webhook", json={})
    assert response.status_code == 403


def test_webhook_accepts_post(client: TestClient) -> None:
    response = client.post(
        "/webhook",
        json={"update_type": "message_created"},
        headers={"X-Max-Bot-Api-Secret": "test-secret"},
    )
    assert response.status_code == 200


def test_webhook_rejects_wrong_secret(monkeypatch: pytest.MonkeyPatch) -> None:
    response = _client(monkeypatch, secret="expected-secret").post("/webhook", json={})
    assert response.status_code == 403


def test_webhook_accepts_matching_secret(monkeypatch: pytest.MonkeyPatch) -> None:
    response = _client(monkeypatch, secret="expected-secret").post(
        "/webhook",
        json={},
        headers={"X-Max-Bot-Api-Secret": "expected-secret"},
    )
    assert response.status_code == 200


def test_webhook_accepts_body_without_size_cap(client: TestClient) -> None:
    response = client.post(
        "/webhook",
        content=b"x" * 70_000,
        headers={
            "X-Max-Bot-Api-Secret": "test-secret",
            "Content-Type": "application/json",
        },
    )
    assert response.status_code == 200
