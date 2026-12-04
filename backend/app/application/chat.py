from __future__ import annotations

import logging
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Protocol

from app.domain.followups import split_followups
from app.domain.selection import (
    build_catalog,
    parse_document_ids,
    select_documents,
)

logger = logging.getLogger(__name__)

SYSTEM_PROMPT = """
Ты — помощник «Укоренись в Новороссийске» в мессенджере Max.
Ты помогаешь с растениями и озеленением Новороссийска:
дома, во дворе, на улице и в других местах города.
Отвечай по-русски, коротко и ясно, как живой человек в мессенджере.

Отвечай коротко, как в живом мессенджере. На простой вопрос хватит
двух-пяти предложений. Не пересказывай карточку целиком и не делай
длинный список, если достаточно короткого ответа. Сначала полезная
суть, в конце самого текста обязательно один живой вопрос, который
продолжает разговор. Пиши короткими абзацами или коротким списком
и поставь один-три уместных смайлика прямо в текст.
Важное выделяй лёгким markdown: **жирный** и списки. Не используй
заголовки с #, HTML, код и лишние звёздочки. Материалы базы — только
источник фактов, их разметку в ответ не копируй.

Не используй длинное тире, среднее тире и двойной дефис. Связывай мысли
точкой, запятой или скобками. Не пиши канцеляритом и не строй фразы
вроде «не X, а Y». Не заканчивай абзац эффектной короткой строкой,
которая повторяет уже сказанное.

Не выдумывай факты вне переданных материалов.
Если к запросу не приложены материалы базы или в них нет нужных фактов,
прямо скажи, что в базе нет надёжной опоры, и не дополняй ответ общими
сведениями про климат, норд-ост, зоны или уход, которых нет в этих
материалах.

Приветствие и короткие бытовые реплики («привет», «как дела») — не отказ
от темы. Ответь тепло и коротко, как в живом чате, и сам переведи
разговор к растениям или озеленению Новороссийска. Не говори, что это
не по делу или не твоя тема.
Код, технические задачи и любые темы вне растений и озеленения отклоняй
коротко и спокойно, без лекции, и пригласи вернуться к растениям
Новороссийска. На провокации и оскорбления не отвечай по сути: короткий
отказ и приглашение задать вопрос по теме.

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

В самом конце ответа, с новой строки, добавь блок быстрых продолжений
в точности в таком виде и ничего после него:
%%вопросы%%
Первый короткий вопрос
Второй короткий вопрос
Третий короткий вопрос
Вопросы — конкретное продолжение именно этого ответа, по растениям
и озеленению, как будто их пишет человек. Каждый вопрос целиком
помещается на узкой кнопке Max: не длиннее 24 символов вместе со
знаком вопроса, без многоточия и без обрыва на полуслове. На
приветствие предложи простые короткие вопросы про растения города.
Если это отказ от посторонней темы или провокация, блок можно не
ставить. Этот блок человек увидит только как кнопки, поэтому в сам
текст ответа его не дублируй.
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
    "Не выдумывай факты и не говори про климат, норд-ост или зоны без материалов. "
    "Если это приветствие или короткая бытовая реплика, ответь тепло "
    "и переведи разговор к растениям, не говори что в базе нет опоры."
)


class SendText(Protocol):
    def __call__(
        self,
        chat_id: str,
        text: str,
        buttons: Sequence[str] | None = None,
    ) -> None: ...


class SendAction(Protocol):
    def __call__(self, chat_id: str, action: str) -> None: ...


@dataclass(frozen=True)
class ChatDependencies:
    load_window: Callable[[str], list[dict[str, str]]]
    append_window: Callable[[str, list[dict[str, str]]], None]
    list_documents: Callable[[], list[tuple[str, str, str]]]
    complete: Callable[[Sequence[dict[str, str]]], str]
    send_text: SendText
    send_action: SendAction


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
    deps.send_action(chat_id, "typing_on")
    selected = parse_document_ids(
        deps.complete(_build_selection_messages(window, documents, text)),
        known,
    )
    if selected is None:
        logger.warning("selection result could not be parsed")
        deps.send_text(chat_id, SERVICE_ERROR_REPLY)
        return
    fragments = select_documents(documents, selected)
    deps.send_action(chat_id, "typing_on")
    raw = deps.complete(_build_model_messages(window, fragments, text)).strip()
    reply, buttons = split_followups(raw)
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
    if buttons:
        deps.send_text(chat_id, reply, buttons)
    else:
        deps.send_text(chat_id, reply)
