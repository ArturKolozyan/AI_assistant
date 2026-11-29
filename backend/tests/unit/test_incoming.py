from app.domain.incoming import extract_user_text_message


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
    assert result == ("99", "Что посадить у моря?")
    assert "Иван" not in result[0]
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
