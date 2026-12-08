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
    complete,
    search=None,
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
        search_documents=search or (lambda question, history: []),
        complete=complete,
        send_text=lambda chat_id, text, buttons=None: sent.append((chat_id, text)),
        send_action=lambda chat_id, action: None,
    )


def test_searches_documents_then_sends_one_model_reply() -> None:
    saved: dict[str, list[dict[str, str]]] = {}
    sent: list[tuple[str, str]] = []
    calls: list[list[dict[str, str]]] = []
    seen_queries: list[tuple[str, list[dict[str, str]]]] = []

    def search(question: str, history: list[dict[str, str]]) -> list[tuple[str, str]]:
        seen_queries.append((question, list(history)))
        return [("Лавр благородный", "Полив умеренный, не заливать.")]

    def complete(messages: list[dict[str, str]]) -> str:
        calls.append(list(messages))
        assert "Лавр" in messages[0]["text"]
        assert "Дуб" not in messages[0]["text"]
        assert messages[-1]["text"] == "Как поливать лавр дома?"
        return "Поливайте умеренно, без застоя воды."

    answer_user_message(
        _deps(saved=saved, sent=sent, complete=complete, search=search),
        "42",
        "Как поливать лавр дома?",
    )
    assert seen_queries == [("Как поливать лавр дома?", [])]
    assert len(calls) == 1
    assert sent == [("42", "Поливайте умеренно, без застоя воды.")]
    assert saved["42"][0]["role"] == "user"
    assert saved["42"][1]["role"] == "assistant"


def test_follow_up_includes_previous_turns_in_the_answer_request() -> None:
    window = [
        {"role": "user", "text": "Расскажи про лавр."},
        {"role": "assistant", "text": "Лавр хорошо растёт в кадке."},
    ]
    calls: list[list[dict[str, str]]] = []
    seen_history: list[list[dict[str, str]]] = []

    def search(question: str, history: list[dict[str, str]]) -> list[tuple[str, str]]:
        seen_history.append(list(history))
        assert question == "а это правда?"
        return []

    def complete(messages: list[dict[str, str]]) -> str:
        calls.append(list(messages))
        return "Да, это так."

    answer_user_message(
        _deps(saved={}, sent=[], complete=complete, search=search, window=window),
        "7",
        "а это правда?",
    )
    assert seen_history == [window]
    assert len(calls) == 1
    roles_and_texts = [(item["role"], item["text"]) for item in calls[0]]
    assert ("user", "Расскажи про лавр.") in roles_and_texts
    assert ("user", "а это правда?") == roles_and_texts[-1]


def test_empty_search_notes_gap_and_saves_reply() -> None:
    saved: dict[str, list[dict[str, str]]] = {}
    sent: list[tuple[str, str]] = []
    seen: list[str] = []

    def complete(messages: list[dict[str, str]]) -> str:
        seen.append(messages[0]["text"])
        return "В базе нет надёжной опоры про кактус."

    answer_user_message(
        _deps(saved=saved, sent=sent, complete=complete),
        "3",
        "Я хочу кактус",
    )
    assert len(seen) == 1
    assert "материалов в базе не найдено" in seen[0]
    assert sent == [("3", "В базе нет надёжной опоры про кактус.")]
    assert saved["3"][1]["text"] == "В базе нет надёжной опоры про кактус."


def test_empty_answer_is_service_error() -> None:
    saved: dict[str, list[dict[str, str]]] = {}
    sent: list[tuple[str, str]] = []

    def search(question: str, history: list[dict[str, str]]) -> list[tuple[str, str]]:
        return [("Лавр благородный", "Полив умеренный, не заливать.")]

    def complete(messages: list[dict[str, str]]) -> str:
        return "  "

    answer_user_message(
        _deps(saved=saved, sent=sent, complete=complete, search=search),
        "2",
        "Как поливать лавр дома?",
    )
    assert sent == [("2", SERVICE_ERROR_REPLY)]
    assert "2" not in saved


def test_standalone_question_uses_only_found_documents() -> None:
    window = [
        {"role": "user", "text": "Я хочу кактус"},
        {"role": "assistant", "text": "В базе нет карточки кактуса."},
    ]
    seen: list[str] = []
    seen_queries: list[str] = []

    def search(question: str, history: list[dict[str, str]]) -> list[tuple[str, str]]:
        seen_queries.append(question)
        assert history == window
        return [("Дуб", "Крупное дерево для двора.")]

    def complete(messages: list[dict[str, str]]) -> str:
        seen.append(messages[0]["text"])
        return "Можно начать с дерева, которому подходят условия города."

    answer_user_message(
        _deps(saved={}, sent=[], complete=complete, search=search, window=window),
        "8",
        "Я хочу вырастить дерево",
    )
    assert seen_queries == ["Я хочу вырастить дерево"]
    assert "Дуб" in seen[0]
    assert "Кактус" not in seen[0]


def test_followup_block_is_stripped_and_sent_as_buttons() -> None:
    saved: dict[str, list[dict[str, str]]] = {}
    sent: list[tuple[str, str]] = []
    buttons_sent: list[list[str] | None] = []

    def send_text(chat_id: str, text: str, buttons: list[str] | None = None) -> None:
        sent.append((chat_id, text))
        buttons_sent.append(buttons)

    def complete(messages: list[dict[str, str]]) -> str:
        return (
            "Нормально, спасибо! Если хотите, подскажу, что посадить во дворе.\n"
            "%%вопросы%%\n"
            "Что посадить во дворе?\n"
            "Что сажать в засуху?\n"
            "Что вырастить дома?"
        )

    answer_user_message(
        ChatDependencies(
            load_window=lambda chat_id: [],
            append_window=lambda chat_id, turns: saved.__setitem__(
                chat_id, append_turns(list(saved.get(chat_id, [])), turns)
            ),
            search_documents=lambda question, history: [],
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
            "Что посадить во дворе?",
            "Что сажать в засуху?",
            "Что вырастить дома?",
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
        return "  "

    answer_user_message(
        ChatDependencies(
            load_window=lambda chat_id: [],
            append_window=lambda chat_id, turns: None,
            search_documents=lambda question, history: [],
            complete=complete,
            send_text=send_text,
            send_action=lambda chat_id, action: None,
        ),
        "1",
        "Напиши функцию на Python",
    )
    assert sent == [("1", SERVICE_ERROR_REPLY)]
    assert buttons_sent == [None]


def test_sends_reply_before_persisting_window() -> None:
    order: list[str] = []
    saved: dict[str, list[dict[str, str]]] = {}

    def append(chat_id: str, turns: list[dict[str, str]]) -> None:
        order.append("append")
        saved[chat_id] = append_turns([], turns)

    def send_text(chat_id: str, text: str, buttons: list[str] | None = None) -> None:
        order.append("send")

    answer_user_message(
        ChatDependencies(
            load_window=lambda chat_id: [],
            append_window=append,
            search_documents=lambda question, history: [],
            complete=lambda messages: "Короткий ответ.",
            send_text=send_text,
            send_action=lambda chat_id, action: None,
        ),
        "9",
        "Как дела?",
    )
    assert order == ["send", "append"]
    assert "9" in saved
