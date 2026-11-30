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


def test_send_text_attaches_message_buttons() -> None:
    response = Mock()
    response.raise_for_status = Mock()
    with patch("app.infrastructure.max_api.httpx.post", return_value=response) as post:
        MaxClient("token-value").send_text(
            "42",
            "Нормально, спасибо!",
            [
                "Что посадить во дворе?",
                "Какие деревья переносят засуху?",
                "Что можно вырастить дома?",
            ],
        )

    payload = post.call_args.kwargs["json"]
    assert payload["text"] == "Нормально, спасибо!"
    assert payload["format"] == "markdown"
    assert payload["attachments"] == [
        {
            "type": "inline_keyboard",
            "payload": {
                "buttons": [
                    [{"type": "message", "text": "Что посадить во дворе?"}],
                    [{"type": "message", "text": "Какие деревья переносят засуху?"}],
                    [{"type": "message", "text": "Что можно вырастить дома?"}],
                ]
            },
        }
    ]


def test_send_action_posts_typing_and_seen() -> None:
    response = Mock()
    response.raise_for_status = Mock()
    with patch("app.infrastructure.max_api.httpx.post", return_value=response) as post:
        client = MaxClient("token-value")
        client.send_action("42", "mark_seen")
        client.send_action("42", "typing_on")

    assert post.call_count == 2
    first, second = post.call_args_list
    assert first.args[0] == f"{API_BASE}/chats/42/actions"
    assert first.kwargs["json"] == {"action": "mark_seen"}
    assert first.kwargs["headers"]["Authorization"] == "token-value"
    assert second.kwargs["json"] == {"action": "typing_on"}
