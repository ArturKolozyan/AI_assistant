from app.domain.dialog import MAX_WINDOW_CHARS, append_turn


def test_append_keeps_order() -> None:
    window = append_turn([], "user", "Как поливать лавр?")
    window = append_turn(window, "assistant", "Поливайте умеренно.")
    assert [item["role"] for item in window] == ["user", "assistant"]
    assert window[0]["text"] == "Как поливать лавр?"


def test_window_evicts_oldest_when_over_limit() -> None:
    window: list[dict[str, str]] = []
    window = append_turn(window, "user", "первая" + "а" * (MAX_WINDOW_CHARS // 2))
    window = append_turn(window, "assistant", "вторая" + "б" * (MAX_WINDOW_CHARS // 2))
    window = append_turn(window, "user", "новый вопрос")
    assert window[-1]["text"] == "новый вопрос"
    assert all("первая" not in item["text"] for item in window)


def test_blank_text_is_ignored() -> None:
    window = append_turn([], "user", "   ")
    assert window == []
