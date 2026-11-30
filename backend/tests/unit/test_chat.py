from app.application.chat import (
    EMPTY_MODEL_REPLY,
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
        send_text=lambda chat_id, text: sent.append((chat_id, text)),
    )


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

    answer_user_message(
        _deps(saved=saved, sent=sent, docs=docs, complete=complete),
        "42",
        "Как поливать лавр дома?",
    )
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

    answer_user_message(
        _deps(saved={}, sent=[], docs=[], complete=complete, window=window),
        "7",
        "а это правда?",
    )
    roles_and_texts = [(item["role"], item["text"]) for item in seen[0]]
    assert ("user", "Расскажи про лавр.") in roles_and_texts
    assert ("user", "а это правда?") == roles_and_texts[-1]


def test_empty_model_reply_sends_topic_refusal() -> None:
    saved: dict[str, list[dict[str, str]]] = {}
    sent: list[tuple[str, str]] = []
    answer_user_message(
        _deps(
            saved=saved,
            sent=sent,
            docs=[],
            complete=lambda messages: "  ",
        ),
        "1",
        "Напиши функцию на Python",
    )
    assert sent == [("1", EMPTY_MODEL_REPLY)]
    assert saved["1"][0]["text"] == "Напиши функцию на Python"
    assert saved["1"][1]["text"] == EMPTY_MODEL_REPLY


def test_empty_model_reply_without_materials_notes_gap() -> None:
    seen: list[str] = []

    def complete(messages: list[dict[str, str]]) -> str:
        seen.append(messages[0]["text"])
        return "В базе нет карточки кактуса."

    answer_user_message(
        _deps(saved={}, sent=[], docs=[], complete=complete),
        "3",
        "Я хочу кактус",
    )
    assert "материалов в базе не найдено" in seen[0]


def test_empty_model_on_found_materials_is_service_error() -> None:
    saved: dict[str, list[dict[str, str]]] = {}
    sent: list[tuple[str, str]] = []
    docs = [
        ("plants/laurus.md", "Лавр благородный", "Полив умеренный, не заливать."),
    ]
    answer_user_message(
        _deps(
            saved=saved,
            sent=sent,
            docs=docs,
            complete=lambda messages: "  ",
        ),
        "2",
        "Как поливать лавр дома?",
    )
    assert sent == [("2", SERVICE_ERROR_REPLY)]
    assert "2" not in saved


def test_standalone_question_does_not_attach_previous_plant() -> None:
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
        return "Можно начать с дерева, которому подходят условия города."

    answer_user_message(
        _deps(saved={}, sent=[], docs=docs, complete=complete, window=window),
        "8",
        "Я хочу вырастить дерево",
    )
    assert "Дуб" in seen[0]
    assert "Кактус" not in seen[0]
