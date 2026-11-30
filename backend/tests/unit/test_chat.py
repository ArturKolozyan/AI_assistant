from app.application.chat import EMPTY_MODEL_REPLY, ChatDependencies, answer_user_message


def test_sends_model_reply_and_stores_window() -> None:
    saved: dict[str, list[dict[str, str]]] = {}
    sent: list[tuple[str, str]] = []
    docs = [
        ("plants/laurus.md", "Лавр благородный", "Полив умеренный, не заливать."),
    ]

    def complete(messages: list[dict[str, str]]) -> str:
        assert messages[0]["role"] == "system"
        assert "Лавр" in messages[0]["text"]
        assert messages[-1]["text"] == "Как поливать лавр дома?"
        return "Поливайте умеренно, без застоя воды."

    deps = ChatDependencies(
        load_window=lambda chat_id: list(saved.get(chat_id, [])),
        save_window=lambda chat_id, messages: saved.__setitem__(chat_id, messages),
        list_documents=lambda: docs,
        complete=complete,
        send_text=lambda chat_id, text: sent.append((chat_id, text)),
    )
    answer_user_message(deps, "42", "Как поливать лавр дома?")
    assert sent == [("42", "Поливайте умеренно, без застоя воды.")]
    assert saved["42"][0]["role"] == "user"
    assert saved["42"][1]["role"] == "assistant"


def test_follow_up_includes_previous_turns() -> None:
    window = [
        {"role": "user", "text": "Расскажи про лавр."},
        {"role": "assistant", "text": "Лавр хорошо растёт в кадке."},
    ]
    seen: list[list[dict[str, str]]] = []

    def complete(messages: list[dict[str, str]]) -> str:
        seen.append(list(messages))
        return "Да, это так."

    deps = ChatDependencies(
        load_window=lambda chat_id: list(window),
        save_window=lambda chat_id, messages: None,
        list_documents=lambda: [],
        complete=complete,
        send_text=lambda chat_id, text: None,
    )
    answer_user_message(deps, "7", "а это правда?")
    roles_and_texts = [(item["role"], item["text"]) for item in seen[0]]
    assert ("user", "Расскажи про лавр.") in roles_and_texts
    assert ("user", "а это правда?") == roles_and_texts[-1]


def test_empty_model_reply_sends_topic_refusal() -> None:
    saved: dict[str, list[dict[str, str]]] = {}
    sent: list[tuple[str, str]] = []
    deps = ChatDependencies(
        load_window=lambda chat_id: list(saved.get(chat_id, [])),
        save_window=lambda chat_id, messages: saved.__setitem__(chat_id, messages),
        list_documents=lambda: [],
        complete=lambda messages: "  ",
        send_text=lambda chat_id, text: sent.append((chat_id, text)),
    )
    answer_user_message(deps, "1", "Напиши функцию на Python")
    assert sent == [("1", EMPTY_MODEL_REPLY)]
    assert saved["1"][0]["text"] == "Напиши функцию на Python"
    assert saved["1"][1]["text"] == EMPTY_MODEL_REPLY
