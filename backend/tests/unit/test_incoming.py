from app.domain.incoming import IncomingText, extract_bot_started, extract_user_text_message
from app.domain.start_payload import PlatformStart, parse_start_payload


def test_extracts_chat_id_and_text_without_personal_fields() -> None:
    payload = {
        "update_type": "message_created",
        "message": {
            "sender": {
                "user_id": 11,
                "first_name": "Иван",
                "last_name": "Петров",
                "username": "ivan",
                "is_bot": False,
            },
            "recipient": {"chat_id": 99},
            "body": {"text": "Что посадить у моря?"},
        },
    }
    result = extract_user_text_message(payload)
    assert result == IncomingText(chat_id="99", text="Что посадить у моря?", message_id=None)
    assert "Иван" not in result.chat_id
    assert "ivan" not in str(result)


def test_ignores_bot_messages_and_empty_text() -> None:
    bot = {
        "message": {
            "sender": {"user_id": 1, "is_bot": True},
            "recipient": {"chat_id": 2},
            "body": {"text": "привет"},
        }
    }
    empty = {
        "message": {
            "sender": {"user_id": 1},
            "recipient": {"chat_id": 2},
            "body": {"text": "  "},
        }
    }
    assert extract_user_text_message(bot) is None
    assert extract_user_text_message(empty) is None
    assert extract_user_text_message({"update_type": "message_removed"}) is None


def test_extract_bot_started_without_pii() -> None:
    payload = {
        "update_type": "bot_started",
        "chat_id": 55,
        "user": {"user_id": 55, "name": "Иван", "username": "ivan"},
        "payload": "123456",
    }
    result = extract_bot_started(payload)
    assert result == ("55", "123456")
    assert "Иван" not in str(result)


def test_parse_start_payload_one_path() -> None:
    assert parse_start_payload("123456") == PlatformStart(code="123456")
    assert parse_start_payload("link:ABC") == PlatformStart(code="ABC")
    both = parse_start_payload(
        "link:ABC:ask:42:%D0%9A%D0%B0%D0%BA%20%D0%BF%D0%BE%D0%BB%D0%B8%D0%B2%D0%B0%D1%82%D1%8C"
    )
    assert both == PlatformStart(code="ABC", plant_id="42", question="Как поливать")
    # Old ask-only payload is no longer a separate path.
    assert parse_start_payload("ask:42:how") is None


def test_extracts_message_mid() -> None:
    payload = {
        "update_type": "message_created",
        "message": {
            "sender": {"user_id": 11, "is_bot": False},
            "recipient": {"chat_id": 99},
            "body": {"mid": "mid-1", "text": "Полив?"},
        },
    }
    assert extract_user_text_message(payload) == IncomingText(
        chat_id="99", text="Полив?", message_id="mid-1"
    )


def test_ignores_message_edited() -> None:
    payload = {
        "update_type": "message_edited",
        "message": {
            "sender": {"user_id": 1, "is_bot": False},
            "recipient": {"chat_id": 2},
            "body": {"text": "Исправленный вопрос"},
        },
    }
    assert extract_user_text_message(payload) is None
