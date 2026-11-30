from __future__ import annotations

import logging
from collections.abc import Callable, Sequence
from dataclasses import dataclass

from app.domain.selection import (
    build_catalog,
    parse_document_ids,
    select_documents,
)

logger = logging.getLogger(__name__)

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
Если к запросу не приложены материалы базы или в них нет нужных фактов,
прямо скажи, что в базе нет надёжной опоры, и не дополняй ответ общими
сведениями про климат, норд-ост, зоны или уход, которых нет в этих
материалах. Если вопроса нет в теме, вежливо откажись и не сочиняй,
даже если материалы приложены. Код, технические задачи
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

SELECTION_PROMPT = """
Ты выбираешь тексты базы знаний для помощника «Укоренись в Новороссийске».
По смыслу нового сообщения реши, какие тексты из каталога нужны для ответа.
Если сообщение — новый самостоятельный вопрос, выбирай только под него
и не подмешивай предыдущую тему. Если это продолжение разговора
(«а это правда?», «а как его поливать?»), учитывай предыдущие реплики.
Если это приветствие, посторонняя тема или в каталоге нет подходящих
текстов, верни пустой список.

Верни только JSON-массив идентификаторов, без другого текста.
Пример: ["plants/028-robinia-pseudoacacia.md","limits.md"]
Или, если ничего не нужно: []
Не больше 6 самых нужных текстов.
""".strip()

SERVICE_ERROR_REPLY = "Сейчас не получилось собрать ответ. Напиши, пожалуйста, ещё раз."

_NO_MATERIALS_NOTE = (
    "Для этого вопроса подходящих материалов в базе не найдено. "
    "Не выдумывай факты и не говори про климат, норд-ост или зоны без материалов."
)


@dataclass(frozen=True)
class ChatDependencies:
    load_window: Callable[[str], list[dict[str, str]]]
    append_window: Callable[[str, list[dict[str, str]]], None]
    list_documents: Callable[[], list[tuple[str, str, str]]]
    complete: Callable[[Sequence[dict[str, str]]], str]
    send_text: Callable[[str, str], None]


def _build_selection_messages(
    window: list[dict[str, str]],
    documents: list[tuple[str, str, str]],
    question: str,
) -> list[dict[str, str]]:
    catalog = build_catalog(documents)
    if not catalog:
        catalog = "Каталог пуст."
    system = SELECTION_PROMPT + "\n\nКаталог текстов базы:\n" + catalog
    messages: list[dict[str, str]] = [{"role": "system", "text": system}]
    for item in window:
        role = "assistant" if item.get("role") == "assistant" else "user"
        messages.append({"role": role, "text": item.get("text", "")})
    messages.append(
        {
            "role": "user",
            "text": (f"Новое сообщение: {question}\nВерни только JSON-массив идентификаторов."),
        }
    )
    return messages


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
    else:
        system += "\n\n" + _NO_MATERIALS_NOTE
    messages: list[dict[str, str]] = [{"role": "system", "text": system}]
    for item in window:
        role = "assistant" if item.get("role") == "assistant" else "user"
        messages.append({"role": role, "text": item.get("text", "")})
    messages.append({"role": "user", "text": question})
    return messages


def answer_user_message(deps: ChatDependencies, chat_id: str, text: str) -> None:
    window = deps.load_window(chat_id)
    documents = deps.list_documents()
    known = {path for path, _title, _body in documents}
    selected = parse_document_ids(
        deps.complete(_build_selection_messages(window, documents, text)),
        known,
    )
    if selected is None:
        logger.warning("selection result could not be parsed")
        deps.send_text(chat_id, SERVICE_ERROR_REPLY)
        return
    fragments = select_documents(documents, selected)
    reply = deps.complete(_build_model_messages(window, fragments, text)).strip()
    if not reply:
        logger.warning("model answer was empty")
        deps.send_text(chat_id, SERVICE_ERROR_REPLY)
        return
    deps.append_window(
        chat_id,
        [
            {"role": "user", "text": text},
            {"role": "assistant", "text": reply},
        ],
    )
    deps.send_text(chat_id, reply)
