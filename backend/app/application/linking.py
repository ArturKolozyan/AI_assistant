from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass

from app.domain.start_payload import AskStart, LinkStart, parse_start_payload
from app.infrastructure.account_store import AccountStore
from app.infrastructure.platform_api import PlatformClient, format_plant_context

logger = logging.getLogger(__name__)

LINK_OK = "Аккаунт связан. Можно спрашивать про растения прямо здесь или из приложения."
LINK_FAIL = "Не получилось связать аккаунт. Открой свежую ссылку из приложения ещё раз."
LINK_DISABLED = "Привязка сейчас недоступна. Можно пользоваться ботом без неё: просто задай вопрос."
ASK_HINT_UNLINKED = (
    "Отвечу по общей базе. Чтобы учитывать твоё растение из приложения, "
    "привяжи аккаунт в профиле на платформе."
)


@dataclass(frozen=True)
class LinkingDependencies:
    accounts: AccountStore
    platform: PlatformClient
    send_text: Callable[[str, str], None]
    answer: Callable[..., None]


def handle_bot_started(deps: LinkingDependencies, chat_id: str, raw_payload: str | None) -> None:
    parsed = parse_start_payload(raw_payload)
    if isinstance(parsed, LinkStart):
        _link_account(deps, chat_id, parsed.code)
        return
    if isinstance(parsed, AskStart):
        link = deps.accounts.get(chat_id)
        if link is None:
            deps.send_text(chat_id, ASK_HINT_UNLINKED)
        deps.answer(chat_id, parsed.question, plant_id=parsed.plant_id)
        return
    # Plain open without payload: stay quiet or short tip — product stays chat-first.
    return


def _link_account(deps: LinkingDependencies, chat_id: str, code: str) -> None:
    if not deps.platform.enabled:
        deps.send_text(chat_id, LINK_DISABLED)
        return
    result = deps.platform.exchange(code)
    if result is None:
        deps.send_text(chat_id, LINK_FAIL)
        return
    deps.accounts.upsert_link(
        chat_id=chat_id,
        platform_user_id=result.user_id,
        grant_token=result.grant_token,
        expires_in=result.expires_in,
    )
    message = LINK_OK
    if result.username:
        message = (
            f"Аккаунт {result.username} связан. "
            "Можно спрашивать про растения прямо здесь или из приложения."
        )
    deps.send_text(chat_id, message)


def load_plant_context(
    accounts: AccountStore,
    platform: PlatformClient,
    chat_id: str,
    plant_id: str | None,
) -> str:
    if not plant_id or not platform.enabled:
        return ""
    link = accounts.get(chat_id)
    if link is None:
        return ""
    grant = link.grant_token if link.grant_valid else None
    plant = platform.get_plant(
        platform_user_id=link.platform_user_id,
        plant_id=plant_id,
        grant_token=grant,
    )
    if plant is None:
        return (
            "Данные растения с платформы сейчас недоступны. "
            "Отвечай только по материалам базы знаний бота и скажи об этом коротко."
        )
    if grant:
        accounts.touch_grant(chat_id)
    return format_plant_context(plant)
