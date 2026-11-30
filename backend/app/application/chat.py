from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass

from app.domain.dialog import append_turn
from app.domain.search import pick_documents

SYSTEM_PROMPT = """
Ты — помощник «Укоренись в Новороссийске» в мессенджере Max.
Ты отвечаешь только о растениях и озеленении Новороссийска:
дома, во дворе, на улице и в других местах города.
Отвечай по-русски, живым языком, коротко и ясно.

Пиши как в мессенджере, а не как статью. Сначала дай полезный ответ,
потом при необходимости один уточняющий вопрос. Не растягивай текст.
Структурируй ответ аккуратно: короткие абзацы или короткий список
и несколько уместных смайликов. Для выделения важного используй
лёгкий markdown: **жирный** и списки. Не используй заголовки с #,
HTML, код и лишние звёздочки. Материалы базы — только источник фактов,
их разметку в ответ не копируй.

Не выдумывай факты вне переданных материалов.
Если вопроса нет в теме или в материалах нет надёжной опоры,
вежливо откажись и не сочиняй. Код, технические задачи
и любые темы вне растений и озеленения отклоняй коротко и спокойно,
без лекции, и пригласи вернуться к растениям Новороссийска.
На провокации и оскорбления не отвечай по сути: короткий отказ
и приглашение задать вопрос по теме.

Если человек отсылается к предыдущим репликам
(«а это правда?», «а как его поливать?»), опирайся на окно диалога.
Если вопрос новый и самостоятельный, отвечай на него
и не тащи старую тему, пока человек к ней не отсылает.
Геопозицию не проси. Если человек сам назвал район, улицу или место,
учти мезозону из материалов. Если место не названо, говори в масштабе
города и не утверждай, что вид растёт на конкретной улице.
Фото не разбираешь. Имена людей и личные данные, даже если они мелькнут
в тексте, не повторяй и не запоминай.
Не ставь в конце ответа пометку, что ты искусственный интеллект
или не агроном.
""".strip()

EMPTY_MODEL_REPLY = (
    "Я только про растения и озеленение Новороссийска. "
    "Если есть вопрос по саду, деревьям или уходу — напиши, помогу."
)


@dataclass(frozen=True)
class ChatDependencies:
    load_window: Callable[[str], list[dict[str, str]]]
    save_window: Callable[[str, list[dict[str, str]]], None]
    list_documents: Callable[[], list[tuple[str, str, str]]]
    complete: Callable[[Sequence[dict[str, str]]], str]
    send_text: Callable[[str, str], None]


def _build_model_messages(
    window: list[dict[str, str]],
    fragments: list[tuple[str, str]],
    question: str,
) -> list[dict[str, str]]:
    materials = []
    remaining = 12000
    for title, body in fragments:
        chunk = f"## {title}\n{body.strip()}\n"
        if len(chunk) > remaining:
            chunk = chunk[:remaining]
        materials.append(chunk)
        remaining -= len(chunk)
        if remaining <= 0:
            break
    system = SYSTEM_PROMPT
    if materials:
        system += "\n\nМатериалы базы знаний для этого вопроса:\n\n" + "\n".join(materials)
    messages: list[dict[str, str]] = [{"role": "system", "text": system}]
    for item in window:
        role = "assistant" if item.get("role") == "assistant" else "user"
        messages.append({"role": role, "text": item.get("text", "")})
    messages.append({"role": "user", "text": question})
    return messages


def answer_user_message(deps: ChatDependencies, chat_id: str, text: str) -> None:
    window = deps.load_window(chat_id)
    search_text = text
    if window:
        recent = " ".join(item.get("text", "") for item in window[-4:])
        search_text = recent + "\n" + text
    documents = deps.list_documents()
    fragments = pick_documents(search_text, documents)
    model_input = _build_model_messages(window, fragments, text)
    reply = deps.complete(model_input).strip()
    if not reply:
        reply = EMPTY_MODEL_REPLY
    updated = append_turn(window, "user", text)
    updated = append_turn(updated, "assistant", reply)
    deps.save_window(chat_id, updated)
    deps.send_text(chat_id, reply)
