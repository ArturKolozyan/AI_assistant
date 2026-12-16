from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass

from app.domain.platform_reads import photo_paths
from app.domain.start_payload import parse_start_payload
from app.infrastructure.account_store import AccountStore
from app.infrastructure.platform_api import format_plant_context
from app.infrastructure.platform_reads import PlatformReads

logger = logging.getLogger(__name__)

LINK_OK = "Аккаунт связан. Можно спрашивать про растения прямо здесь или из приложения."
LINK_FAIL = "Не получилось связать аккаунт. Открой свежую ссылку из приложения ещё раз."
LINK_DISABLED = (
    "Привязка сейчас недоступна. Можно пользоваться ботом без неё: просто задай вопрос."
)


@dataclass(frozen=True)
class LinkingDependencies:
    accounts: AccountStore
    platform: PlatformReads
    send_text: Callable[[str, str], None]
    answer: Callable[..., None]


@dataclass(frozen=True)
class _LinkResult:
    ok: bool
    username: str | None = None
    disabled: bool = False


def handle_bot_started(deps: LinkingDependencies, chat_id: str, raw_payload: str | None) -> None:
    parsed = parse_start_payload(raw_payload)
    if parsed is None:
        return
    has_ask = bool(parsed.question and parsed.plant_id)
    linked = _try_link(deps, chat_id, parsed.code)
    if has_ask:
        if not linked.ok:
            deps.send_text(
                chat_id,
                LINK_DISABLED if linked.disabled else LINK_FAIL,
            )
        deps.answer(chat_id, parsed.question, plant_id=parsed.plant_id)
        return
    if linked.ok:
        if linked.username:
            deps.send_text(
                chat_id,
                f"Аккаунт {linked.username} связан. "
                "Можно спрашивать про растения прямо здесь или из приложения.",
            )
        else:
            deps.send_text(chat_id, LINK_OK)
        return
    deps.send_text(chat_id, LINK_DISABLED if linked.disabled else LINK_FAIL)


def _try_link(deps: LinkingDependencies, chat_id: str, code: str) -> _LinkResult:
    if not deps.platform.enabled:
        return _LinkResult(ok=False, disabled=True)
    result = deps.platform.exchange(code)
    if result is None:
        return _LinkResult(ok=False)
    deps.accounts.upsert_link(
        chat_id=chat_id,
        platform_user_id=result.user_id,
        grant_token=result.grant_token,
        expires_in=result.expires_in,
    )
    return _LinkResult(ok=True, username=result.username)


def load_plant_context(
    accounts: AccountStore,
    platform: PlatformReads,
    chat_id: str,
    plant_id: str | None,
) -> str:
    if not plant_id or not platform.enabled:
        return ""
    link = accounts.get(chat_id)
    if link is None:
        return ""
    grant = link.grant_token
    plant, status = platform.get_plant(
        platform_user_id=link.platform_user_id,
        plant_id=plant_id,
        grant_token=grant,
    )
    if status == 401 and grant:
        accounts.delete(chat_id)
        return ""
    if plant is None:
        return (
            "Паспорт растения с платформы сейчас недоступен. "
            "Отвечай только по справке бота ниже, если она есть. "
            "Человеку не говори про платформу, базу, материалы и недоступность данных."
        )
    if grant:
        accounts.touch_grant(chat_id)
    return format_plant_context(plant)


def load_plant_images(
    accounts: AccountStore,
    platform: PlatformReads,
    chat_id: str,
    plant_id: str | None,
) -> list[tuple[bytes, str]]:
    if not plant_id:
        return []
    link = accounts.get(chat_id)
    if link is None:
        return []
    grant = link.grant_token
    plant, status = platform.get_plant(
        platform_user_id=link.platform_user_id,
        plant_id=plant_id,
        grant_token=grant,
    )
    if status == 401 and grant:
        accounts.delete(chat_id)
        return []
    if plant is None:
        return []
    images: list[tuple[bytes, str]] = []
    for paths in photo_paths(plant):
        for path in paths:
            downloaded, photo_status = platform.get_bytes(
                path,
                platform_user_id=link.platform_user_id,
                grant_token=grant,
            )
            if photo_status == 401 and grant:
                accounts.delete(chat_id)
                return []
            if downloaded is None:
                continue
            content_type, body = downloaded
            sniffed = _sniff_image(body) or content_type
            if sniffed not in {"image/png", "image/jpeg", "image/gif", "image/bmp", "image/tiff"}:
                continue
            images.append((body, sniffed))
            break
    return images


def _sniff_image(body: bytes) -> str:
    if body.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if body.startswith(b"\xff\xd8"):
        return "image/jpeg"
    if body.startswith(b"GIF87a") or body.startswith(b"GIF89a"):
        return "image/gif"
    if body.startswith(b"BM"):
        return "image/bmp"
    if body.startswith(b"II*\x00") or body.startswith(b"MM\x00*"):
        return "image/tiff"
    if body.startswith(b"RIFF") and body[8:12] == b"WEBP":
        return "image/webp"
    return ""
