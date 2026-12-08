from unittest.mock import Mock, patch

import httpx
import pytest
from app.infrastructure.gigachat_api import CHAT_URL, MODEL, GigaChatClient


def _client_with_post(post) -> GigaChatClient:
    client = GigaChatClient("secret-key")
    client._client = Mock()
    client._client.post = post
    return client


def test_complete_sends_bearer_request_to_cloud_ru() -> None:
    response = Mock()
    response.status_code = 200
    response.raise_for_status = Mock()
    response.json.return_value = {"choices": [{"message": {"content": "  Поливайте умеренно.  "}}]}
    post = Mock(return_value=response)

    reply = _client_with_post(post).complete(
        [
            {"role": "system", "text": "Правила"},
            {"role": "user", "text": "Как поливать лавр?"},
        ]
    )

    assert reply == "Поливайте умеренно."
    post.assert_called_once()
    args, kwargs = post.call_args
    assert args[0] == CHAT_URL
    payload = kwargs["json"]
    assert payload["model"] == MODEL
    assert payload["messages"] == [
        {"role": "system", "content": "Правила"},
        {"role": "user", "content": "Как поливать лавр?"},
    ]
    assert payload["max_tokens"] == 500
    assert payload["temperature"] == 0.5
    assert payload["presence_penalty"] == 0
    assert payload["top_p"] == 0.95
    assert payload["provider"] == {"sort": "latency"}


def test_complete_requires_credentials() -> None:
    with pytest.raises(RuntimeError, match="GIGACHAT_CREDENTIALS"):
        GigaChatClient("  ").complete([{"role": "user", "text": "Привет"}])


def test_complete_returns_empty_without_choices() -> None:
    response = Mock()
    response.status_code = 200
    response.raise_for_status = Mock()
    response.json.return_value = {"choices": []}
    post = Mock(return_value=response)
    assert _client_with_post(post).complete([{"role": "user", "text": "?"}]) == ""


def test_complete_raises_on_http_error() -> None:
    response = Mock()
    response.status_code = 400
    response.raise_for_status.side_effect = httpx.HTTPStatusError(
        "bad", request=Mock(), response=Mock()
    )
    post = Mock(return_value=response)
    with pytest.raises(httpx.HTTPStatusError):
        _client_with_post(post).complete([{"role": "user", "text": "?"}])


def _response(payload: dict, status_code: int = 200) -> Mock:
    response = Mock()
    response.status_code = status_code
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
    post = Mock(side_effect=[empty, ok])
    with patch("app.infrastructure.gigachat_api.time.sleep"):
        reply = _client_with_post(post).complete([{"role": "user", "text": "Как дела?"}])
    assert reply == "[]"
    assert post.call_count == 2


def test_complete_returns_empty_after_retries() -> None:
    empty = _response(
        {"choices": [{"finish_reason": "content_filter", "message": {"content": None}}]}
    )
    post = Mock(side_effect=[empty, empty, empty])
    with patch("app.infrastructure.gigachat_api.time.sleep"):
        assert _client_with_post(post).complete([{"role": "user", "text": "?"}]) == ""
    assert post.call_count == 3


def test_complete_retries_connection_reset_then_returns_text() -> None:
    ok = _response({"choices": [{"message": {"content": "Полейте утром."}}]})
    post = Mock(side_effect=[httpx.ConnectError("Connection reset by peer"), ok])
    with patch("app.infrastructure.gigachat_api.time.sleep") as slept:
        reply = _client_with_post(post).complete([{"role": "user", "text": "Как поливать?"}])
    assert reply == "Полейте утром."
    assert post.call_count == 2
    slept.assert_called_once()


def test_complete_retries_temporary_http_then_returns_text() -> None:
    busy = Mock()
    busy.status_code = 503
    busy.raise_for_status = Mock()
    ok = _response({"choices": [{"message": {"content": "Кратко."}}]})
    post = Mock(side_effect=[busy, ok])
    with patch("app.infrastructure.gigachat_api.time.sleep"):
        reply = _client_with_post(post).complete([{"role": "user", "text": "?"}])
    assert reply == "Кратко."
    assert post.call_count == 2


def test_complete_raises_after_transport_retries() -> None:
    error = httpx.ConnectError("Connection reset by peer")
    post = Mock(side_effect=error)
    with patch("app.infrastructure.gigachat_api.time.sleep"):
        with pytest.raises(httpx.ConnectError):
            _client_with_post(post).complete([{"role": "user", "text": "?"}])
    assert post.call_count == 3
