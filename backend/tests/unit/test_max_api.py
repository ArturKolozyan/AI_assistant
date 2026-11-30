from unittest.mock import Mock, patch

from app.infrastructure.max_api import API_BASE, MaxClient


def test_send_text_uses_markdown_format() -> None:
    response = Mock()
    response.raise_for_status = Mock()
    with patch("app.infrastructure.max_api.httpx.post", return_value=response) as post:
        MaxClient("token-value").send_text("42", "Поливайте **умеренно**.")

    post.assert_called_once()
    args, kwargs = post.call_args
    assert args[0] == f"{API_BASE}/messages"
    assert kwargs["params"] == {"chat_id": 42}
    assert kwargs["headers"]["Authorization"] == "token-value"
    assert kwargs["json"] == {"text": "Поливайте **умеренно**.", "format": "markdown"}
