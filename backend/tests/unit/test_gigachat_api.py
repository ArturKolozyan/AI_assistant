from unittest.mock import Mock, patch

import httpx
import pytest
from app.infrastructure.gigachat_api import CHAT_URL, MODEL, GigaChatClient


def test_complete_sends_bearer_request_to_cloud_ru() -> None:
    response = Mock()
    response.raise_for_status = Mock()
    response.json.return_value = {
        "choices": [{"message": {"content": "  Поливайте умеренно.  "}}]
    }

    with patch("app.infrastructure.gigachat_api.httpx.post", return_value=response) as post:
        reply = GigaChatClient("secret-key").complete(
            [
                {"role": "system", "text": "Правила"},
                {"role": "user", "text": "Как поливать лавр?"},
            ]
        )

    assert reply == "Поливайте умеренно."
    post.assert_called_once()
    args, kwargs = post.call_args
    assert args[0] == CHAT_URL
    assert kwargs["headers"]["Authorization"] == "Bearer secret-key"
    payload = kwargs["json"]
    assert payload["model"] == MODEL
    assert payload["messages"] == [
        {"role": "system", "content": "Правила"},
        {"role": "user", "content": "Как поливать лавр?"},
    ]
    assert payload["max_tokens"] == 2500
    assert payload["temperature"] == 0.5
    assert payload["presence_penalty"] == 0
    assert payload["top_p"] == 0.95
    assert payload["provider"] == {"sort": "price"}
    assert kwargs["timeout"] == 90.0


def test_complete_requires_credentials() -> None:
    with pytest.raises(RuntimeError, match="GIGACHAT_CREDENTIALS"):
        GigaChatClient("  ").complete([{"role": "user", "text": "Привет"}])


def test_complete_returns_empty_without_choices() -> None:
    response = Mock()
    response.raise_for_status = Mock()
    response.json.return_value = {"choices": []}
    with patch("app.infrastructure.gigachat_api.httpx.post", return_value=response):
        assert GigaChatClient("key").complete([{"role": "user", "text": "?"}]) == ""


def test_complete_raises_on_http_error() -> None:
    response = Mock()
    response.raise_for_status.side_effect = httpx.HTTPStatusError(
        "bad", request=Mock(), response=Mock()
    )
    with patch("app.infrastructure.gigachat_api.httpx.post", return_value=response):
        with pytest.raises(httpx.HTTPStatusError):
            GigaChatClient("key").complete([{"role": "user", "text": "?"}])
