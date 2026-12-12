from __future__ import annotations

import logging
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Protocol

from app.domain.dialog import recent_exchange
from app.domain.evidence import compact_evidence
from app.domain.followups import split_followups

logger = logging.getLogger(__name__)

SYSTEM_PROMPT = """
Ты — помощник «Укоренись в Новороссийске» в мессенджере Max.
Помогаешь с растениями и озеленением Новороссийска: дома, во дворе, на улице.
Отвечай по-русски, коротко и ясно, как живой человек в чате.
Пиши просто: школьнику, родителю и учителю без лекции и без сюсюканья.

На обычный вопрос по теме отвечай структурированно, а не сплошным рассказом.
Первая строка сразу отвечает на вопрос. Если в ответе есть растение, выдели его название жирным.
Если фактов несколько, это сравнение или подбор, ниже короткий список,
обычно из двух-четырёх пунктов.
Если хватает одного факта, списка нет: остаётся первая строка.
Без обязательного вступления, вывода и вопроса в конце. Не пересказывай справку целиком.
Приветствие, отказ от посторонней темы или «по этому не скажу точно» — совсем коротко,
без вступления и вывода.

Короткие абзацы или короткий список, один-три уместных смайлика в тексте.
Важное выделяй лёгким markdown: **жирный** и списки. Не используй заголовки с #,
HTML, код и лишние звёздочки. Справка ниже — только источник фактов для тебя;
её разметку и служебные пометки в ответ не копируй.

Не используй длинное тире, среднее тире и двойной дефис. Связывай мысли точкой,
запятой или скобками. Не пиши канцеляритом и оборотами «не X, а Y».
Не заканчивай абзац эффектной короткой строкой, которая повторяет уже сказанное.

Не выдумывай факты вне переданной справки.
Если справки нет или в ней нет нужных фактов, коротко скажи по-человечески, что
по этому не уверен или не скажешь точно. Не дополняй ответ общими сведениями про
климат, норд-ост, зоны или уход, которых нет в справке.
Никогда не упоминай базу, материалы, поиск, сервер, платформу как систему,
файлы, карточки «из базы» и другие технические внутренности.

Приветствие и короткие бытовые реплики («привет», «как дела») — не отказ от темы.
Ответь тепло и коротко и сам переведи разговор к растениям или озеленению Новороссийска.
Код, технические задачи и темы вне растений и озеленения отклоняй коротко и спокойно
и пригласи вернуться к растениям Новороссийска. На провокации и оскорбления не отвечай
по сути: короткий отказ и приглашение задать вопрос по теме.

Если человек отсылается к предыдущим репликам, опирайся на последний обмен диалога.
Если вопрос новый и самостоятельный, не тащи прошлую тему.
Геопозицию не проси. Если человек сам назвал район, улицу или место, учти мезозону
из справки. Если место не названо, говори в масштабе города.
Фото не разбираешь. Имена людей и личные данные не повторяй и не запоминай.
Не ставь в конце пометку, что ты искусственный интеллект или не агроном.

В самом конце ответа, с новой строки, добавь блок быстрых продолжений точно в таком
виде и ничего после него:
%%вопросы%%
Первый короткий вопрос
Второй короткий вопрос
Третий короткий вопрос
Вопросы — конкретное продолжение этого ответа, по растениям и озеленению.
Каждый не длиннее 24 символов вместе со знаком вопроса, без многоточия и без обрыва.
Не повторяй дословно финальный вопрос из текста ответа. На приветствие предложи
простые короткие вопросы про растения города. При отказе от посторонней темы или
провокации блок можно не ставить. Этот блок человек увидит только как кнопки.
""".strip()

SERVICE_ERROR_REPLY = "Сейчас не получилось собрать ответ. Напиши, пожалуйста, ещё раз."

_NO_MATERIALS_NOTE = (
    "Для этого вопроса справки нет. "
    "Не выдумывай факты и не говори про климат, норд-ост или зоны без справки. "
    "Если это приветствие или короткая бытовая реплика, ответь тепло "
    "и переведи разговор к растениям, без фраз про отсутствие фактов. "
    "Иначе коротко скажи, что по этому не скажешь точно. "
    "Не упоминай базу, материалы, поиск и устройство бота."
)

_MATERIALS_BUDGET = 2000


class SendText(Protocol):
    def __call__(
        self,
        chat_id: str,
        text: str,
        buttons: Sequence[str] | None = None,
        images: Sequence[tuple[bytes, str]] | None = None,
    ) -> None: ...


class SendAction(Protocol):
    def __call__(self, chat_id: str, action: str) -> None: ...


@dataclass(frozen=True)
class ChatDependencies:
    load_window: Callable[[str], list[dict[str, str]]]
    append_window: Callable[[str, list[dict[str, str]]], None]
    search_documents: Callable[[str, list[dict[str, str]]], list[tuple[str, str]]]
    complete: Callable[[Sequence[dict[str, str]]], str]
    send_text: SendText
    send_action: SendAction
    load_plant_context: Callable[[str, str | None], str] | None = None
    load_plant_images: Callable[[str, str | None], list[tuple[bytes, str]]] | None = None



def _clip_packed(text: str, limit: int) -> str:
    if limit <= 0:
        return ""
    if len(text) <= limit:
        return text
    cut = text.rfind("\n", 0, limit)
    if cut < limit // 2:
        cut = limit
    return text[:cut].rstrip()


def _build_model_messages(
    window: list[dict[str, str]],
    fragments: list[tuple[str, str]],
    question: str,
    plant_context: str = "",
) -> list[dict[str, str]]:
    materials = []
    remaining = _MATERIALS_BUDGET
    for title, body in fragments:
        stripped = body.strip()
        if stripped.startswith("#"):
            piece = _clip_packed(stripped, remaining)
        else:
            piece = compact_evidence(title, body, remaining)
        if not piece:
            break
        materials.append(piece)
        remaining -= len(piece)
        if remaining <= 0:
            break
    system = SYSTEM_PROMPT
    if plant_context.strip():
        system += "\n\n" + plant_context.strip()
    if materials:
        header = (
            "\n\nСправка для ответа "
            "(только для тебя, человеку не цитируй служебное):\n\n"
        )
        system += header + "\n".join(materials)
    else:
        system += "\n\n" + _NO_MATERIALS_NOTE
    messages: list[dict[str, str]] = [{"role": "system", "text": system}]
    for item in window:
        role = "assistant" if item.get("role") == "assistant" else "user"
        messages.append({"role": role, "text": item.get("text", "")})
    messages.append({"role": "user", "text": question})
    return messages


def answer_user_message(
    deps: ChatDependencies,
    chat_id: str,
    text: str,
    *,
    plant_id: str | None = None,
) -> None:
    t0 = time.perf_counter()
    window = deps.load_window(chat_id)
    context = recent_exchange(window)
    t_window = time.perf_counter()
    fragments = deps.search_documents(text, context)
    t_search = time.perf_counter()
    plant_context = ""
    if deps.load_plant_context is not None:
        plant_context = deps.load_plant_context(chat_id, plant_id) or ""
    t_platform = time.perf_counter()
    raw = deps.complete(
        _build_model_messages(context, fragments, text, plant_context=plant_context)
    ).strip()
    t_model = time.perf_counter()
    reply, buttons = split_followups(raw)
    if not reply:
        logger.warning("model answer was empty")
        deps.send_text(chat_id, SERVICE_ERROR_REPLY)
        return
    images: list[tuple[bytes, str]] = []
    if plant_id and deps.load_plant_images is not None:
        try:
            images = deps.load_plant_images(chat_id, plant_id) or []
        except Exception:
            logger.exception("failed to load plant images chat_id=%s", chat_id)
            images = []
    if images:
        deps.send_text(chat_id, reply, buttons or None, images)
    elif buttons:
        deps.send_text(chat_id, reply, buttons)
    else:
        deps.send_text(chat_id, reply)
    t_send = time.perf_counter()
    try:
        deps.append_window(
            chat_id,
            [
                {"role": "user", "text": text},
                {"role": "assistant", "text": reply},
            ],
        )
    except Exception:
        logger.exception("failed to persist dialog window chat_id=%s", chat_id)
    t_end = time.perf_counter()
    logger.info(
        "stage_ms chat_id=%s window=%.0f search=%.0f platform=%.0f "
        "model=%.0f send=%.0f persist=%.0f total=%.0f",
        chat_id,
        (t_window - t0) * 1000,
        (t_search - t_window) * 1000,
        (t_platform - t_search) * 1000,
        (t_model - t_platform) * 1000,
        (t_send - t_model) * 1000,
        (t_end - t_send) * 1000,
        (t_end - t0) * 1000,
    )
