from unittest.mock import Mock, patch

import httpx
import pytest
from app.infrastructure.gigachat_api import CHAT_URL, MODEL, GigaChatClient


def test_complete_sends_bearer_request_to_cloud_ru() -> None:
    response = Mock()
    response.raise_for_status = Mock()
    response.json.return_value = {"choices": [{"message": {"content": "  Поливайте умеренно.  "}}]}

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
    assert payload["max_tokens"] == 800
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


def _response(payload: dict) -> Mock:
    response = Mock()
    response.raise_for_status = Mock()
    response.json.return_value = payload
    return response


def test_complete_retries_empty_content_then_returns_text() -> None:
    empty = _response(
        {
            "choices": [{"finish_reason": "content_filter", "message": {"content": None}}],
            "usage": {"prompt_tokens": 1, "total_tokens": 1},
        }
    )
    ok = _response({"choices": [{"message": {"content": "[]"}}]})
    with (
        patch("app.infrastructure.gigachat_api.httpx.post", side_effect=[empty, ok]) as post,
        patch("app.infrastructure.gigachat_api.time.sleep"),
    ):
        reply = GigaChatClient("key").complete([{"role": "user", "text": "Как дела?"}])
    assert reply == "[]"
    assert post.call_count == 2


def test_complete_returns_empty_after_retries() -> None:
    empty = _response(
        {"choices": [{"finish_reason": "content_filter", "message": {"content": None}}]}
    )
    with (
        patch(
            "app.infrastructure.gigachat_api.httpx.post",
            side_effect=[empty, empty, empty],
        ) as post,
        patch("app.infrastructure.gigachat_api.time.sleep"),
    ):
        assert GigaChatClient("key").complete([{"role": "user", "text": "?"}]) == ""
    assert post.call_count == 3


def test_complete_retries_connection_reset_then_returns_text() -> None:
    ok = _response({"choices": [{"message": {"content": "Полейте утром."}}]})
    with (
        patch(
            "app.infrastructure.gigachat_api.httpx.post",
            side_effect=[httpx.ConnectError("Connection reset by peer"), ok],
        ) as post,
        patch("app.infrastructure.gigachat_api.time.sleep") as slept,
    ):
        reply = GigaChatClient("key").complete([{"role": "user", "text": "Как поливать?"}])
    assert reply == "Полейте утром."
    assert post.call_count == 2
    slept.assert_called_once()


def test_complete_retries_temporary_http_then_returns_text() -> None:
    busy = Mock()
    busy.status_code = 503
    busy.raise_for_status = Mock()
    ok = _response({"choices": [{"message": {"content": "Кратко."}}]})
    with (
        patch(
            "app.infrastructure.gigachat_api.httpx.post",
            side_effect=[busy, ok],
        ) as post,
        patch("app.infrastructure.gigachat_api.time.sleep"),
    ):
        reply = GigaChatClient("key").complete([{"role": "user", "text": "?"}])
    assert reply == "Кратко."
    assert post.call_count == 2


def test_complete_raises_after_transport_retries() -> None:
    error = httpx.ConnectError("Connection reset by peer")
    with (
        patch("app.infrastructure.gigachat_api.httpx.post", side_effect=error) as post,
        patch("app.infrastructure.gigachat_api.time.sleep"),
    ):
        with pytest.raises(httpx.ConnectError):
            GigaChatClient("key").complete([{"role": "user", "text": "?"}])
    assert post.call_count == 3
