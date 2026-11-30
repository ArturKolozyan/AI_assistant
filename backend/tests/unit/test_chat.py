from app.application.chat import (
    SERVICE_ERROR_REPLY,
    ChatDependencies,
    answer_user_message,
)
from app.domain.dialog import append_turns


def _deps(
    *,
    saved: dict[str, list[dict[str, str]]],
    sent: list[tuple[str, str]],
    docs: list[tuple[str, str, str]],
    complete,
    window: list[dict[str, str]] | None = None,
) -> ChatDependencies:
    def load(chat_id: str) -> list[dict[str, str]]:
        if window is not None:
            return list(window)
        return list(saved.get(chat_id, []))

    def append(chat_id: str, turns: list[dict[str, str]]) -> None:
        saved[chat_id] = append_turns(list(saved.get(chat_id, [])), turns)

    return ChatDependencies(
        load_window=load,
        append_window=append,
        list_documents=lambda: docs,
        complete=complete,
        send_text=lambda chat_id, text, buttons=None: sent.append((chat_id, text)),
        send_action=lambda chat_id, action: None,
    )


def test_selects_documents_then_sends_model_reply() -> None:
    saved: dict[str, list[dict[str, str]]] = {}
    sent: list[tuple[str, str]] = []
    docs = [
        ("plants/laurus.md", "Лавр благородный", "Полив умеренный, не заливать."),
        ("plants/oak.md", "Дуб", "Крупное дерево для двора."),
    ]
    calls: list[list[dict[str, str]]] = []

    def complete(messages: list[dict[str, str]]) -> str:
        calls.append(list(messages))
        if len(calls) == 1:
            assert messages[0]["text"].startswith("Ты выбираешь тексты")
            assert "plants/laurus.md" in messages[0]["text"]
            assert "Как поливать лавр дома?" in messages[-1]["text"]
            return '["plants/laurus.md"]'
        assert "Лавр" in messages[0]["text"]
        assert "Дуб" not in messages[0]["text"]
        assert messages[-1]["text"] == "Как поливать лавр дома?"
        return "Поливайте умеренно, без застоя воды."

    answer_user_message(
        _deps(saved=saved, sent=sent, docs=docs, complete=complete),
        "42",
        "Как поливать лавр дома?",
    )
    assert len(calls) == 2
    assert sent == [("42", "Поливайте умеренно, без застоя воды.")]
    assert saved["42"][0]["role"] == "user"
    assert saved["42"][1]["role"] == "assistant"


def test_follow_up_includes_previous_turns_in_both_requests() -> None:
    window = [
        {"role": "user", "text": "Расскажи про лавр."},
        {"role": "assistant", "text": "Лавр хорошо растёт в кадке."},
    ]
    calls: list[list[dict[str, str]]] = []

    def complete(messages: list[dict[str, str]]) -> str:
        calls.append(list(messages))
        if len(calls) == 1:
            roles_and_texts = [(item["role"], item["text"]) for item in messages]
            assert ("user", "Расскажи про лавр.") in roles_and_texts
            assert "а это правда?" in messages[-1]["text"]
            return "[]"
        return "Да, это так."

    answer_user_message(
        _deps(saved={}, sent=[], docs=[], complete=complete, window=window),
        "7",
        "а это правда?",
    )
    roles_and_texts = [(item["role"], item["text"]) for item in calls[1]]
    assert ("user", "Расскажи про лавр.") in roles_and_texts
    assert ("user", "а это правда?") == roles_and_texts[-1]


def test_unreadable_selection_is_service_error() -> None:
    saved: dict[str, list[dict[str, str]]] = {}
    sent: list[tuple[str, str]] = []
    calls = 0

    def complete(messages: list[dict[str, str]]) -> str:
        nonlocal calls
        calls += 1
        return "не смог выбрать"

    answer_user_message(
        _deps(saved=saved, sent=sent, docs=[], complete=complete),
        "1",
        "Напиши функцию на Python",
    )
    assert calls == 1
    assert sent == [("1", SERVICE_ERROR_REPLY)]
    assert "1" not in saved


def test_empty_selection_notes_gap_and_saves_reply() -> None:
    saved: dict[str, list[dict[str, str]]] = {}
    sent: list[tuple[str, str]] = []
    seen: list[str] = []

    def complete(messages: list[dict[str, str]]) -> str:
        seen.append(messages[0]["text"])
        if len(seen) == 1:
            return "[]"
        return "В базе нет надёжной опоры про кактус."

    answer_user_message(
        _deps(saved=saved, sent=sent, docs=[], complete=complete),
        "3",
        "Я хочу кактус",
    )
    assert "материалов в базе не найдено" in seen[1]
    assert sent == [("3", "В базе нет надёжной опоры про кактус.")]
    assert saved["3"][1]["text"] == "В базе нет надёжной опоры про кактус."


def test_empty_answer_is_service_error() -> None:
    saved: dict[str, list[dict[str, str]]] = {}
    sent: list[tuple[str, str]] = []
    docs = [
        ("plants/laurus.md", "Лавр благородный", "Полив умеренный, не заливать."),
    ]

    def complete(messages: list[dict[str, str]]) -> str:
        if messages[0]["text"].startswith("Ты выбираешь тексты"):
            return '["plants/laurus.md"]'
        return "  "

    answer_user_message(
        _deps(saved=saved, sent=sent, docs=docs, complete=complete),
        "2",
        "Как поливать лавр дома?",
    )
    assert sent == [("2", SERVICE_ERROR_REPLY)]
    assert "2" not in saved


def test_standalone_question_uses_only_selected_documents() -> None:
    window = [
        {"role": "user", "text": "Я хочу кактус"},
        {"role": "assistant", "text": "В базе нет карточки кактуса."},
    ]
    docs = [
        ("plants/cactus.md", "Кактус", "Колючий кактус для коллекции."),
        ("plants/oak.md", "Дуб", "Крупное дерево для двора."),
    ]
    seen: list[str] = []

    def complete(messages: list[dict[str, str]]) -> str:
        seen.append(messages[0]["text"])
        if len(seen) == 1:
            roles_and_texts = [(item["role"], item["text"]) for item in messages]
            assert ("user", "Я хочу кактус") in roles_and_texts
            assert "Я хочу вырастить дерево" in messages[-1]["text"]
            return '["plants/oak.md"]'
        return "Можно начать с дерева, которому подходят условия города."

    answer_user_message(
        _deps(saved={}, sent=[], docs=docs, complete=complete, window=window),
        "8",
        "Я хочу вырастить дерево",
    )
    assert "Дуб" in seen[1]
    assert "Кактус" not in seen[1]


def test_followup_block_is_stripped_and_sent_as_buttons() -> None:
    saved: dict[str, list[dict[str, str]]] = {}
    sent: list[tuple[str, str]] = []
    buttons_sent: list[list[str] | None] = []

    def send_text(chat_id: str, text: str, buttons: list[str] | None = None) -> None:
        sent.append((chat_id, text))
        buttons_sent.append(buttons)

    def complete(messages: list[dict[str, str]]) -> str:
        if messages[0]["text"].startswith("Ты выбираешь тексты"):
            return "[]"
        return (
            "Нормально, спасибо! Если хотите, подскажу, что посадить во дворе.\n"
            "%%вопросы%%\n"
            "Что посадить во дворе в Новороссийске?\n"
            "Какие деревья хорошо переносят засуху?\n"
            "Что можно вырастить дома?"
        )

    from app.application.chat import ChatDependencies
    from app.domain.dialog import append_turns

    def load(chat_id: str) -> list[dict[str, str]]:
        return list(saved.get(chat_id, []))

    def append(chat_id: str, turns: list[dict[str, str]]) -> None:
        saved[chat_id] = append_turns(list(saved.get(chat_id, [])), turns)

    answer_user_message(
        ChatDependencies(
            load_window=load,
            append_window=append,
            list_documents=lambda: [],
            complete=complete,
            send_text=send_text,
            send_action=lambda chat_id, action: None,
        ),
        "5",
        "Как дела?",
    )
    assert sent == [("5", "Нормально, спасибо! Если хотите, подскажу, что посадить во дворе.")]
    assert buttons_sent == [
        [
            "Что посадить во дворе в Новороссийске?",
            "Какие деревья хорошо переносят засуху?",
            "Что можно вырастить дома?",
        ]
    ]
    assert "%%вопросы%%" not in saved["5"][1]["text"]


def test_service_error_has_no_buttons() -> None:
    buttons_sent: list[list[str] | None] = []
    sent: list[tuple[str, str]] = []

    def send_text(chat_id: str, text: str, buttons: list[str] | None = None) -> None:
        sent.append((chat_id, text))
        buttons_sent.append(buttons)

    def complete(messages: list[dict[str, str]]) -> str:
        return "не смог выбрать"

    answer_user_message(
        ChatDependencies(
            load_window=lambda chat_id: [],
            append_window=lambda chat_id, turns: None,
            list_documents=lambda: [],
            complete=complete,
            send_text=send_text,
            send_action=lambda chat_id, action: None,
        ),
        "1",
        "Напиши функцию на Python",
    )
    assert sent == [("1", SERVICE_ERROR_REPLY)]
    assert buttons_sent == [None]
