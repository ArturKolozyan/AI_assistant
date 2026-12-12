from __future__ import annotations

import logging
from functools import lru_cache

from psycopg_pool import NullConnectionPool

from app.application.chat import SERVICE_ERROR_REPLY, ChatDependencies, answer_user_message
from app.application.linking import (
    LinkingDependencies,
    handle_bot_started,
    load_plant_context,
    load_plant_images,
)
from app.infrastructure.account_store import AccountStore
from app.infrastructure.config.settings import Settings
from app.infrastructure.dialog_store import DialogStore
from app.infrastructure.gigachat_api import GigaChatClient
from app.infrastructure.knowledge import knowledge_base_path, load_documents
from app.infrastructure.max_api import MaxClient
from app.infrastructure.mcp_client import McpClient
from app.infrastructure.mcp_server import McpSessions, handle_mcp_payload
from app.infrastructure.platform_api import PlatformClient
from app.infrastructure.platform_reads import PlatformReads
from app.infrastructure.processed_store import ProcessedMessageStore
from app.infrastructure.retrieval import FastembedEmbedder, HybridRetriever

logger = logging.getLogger(__name__)

_chat_deps: ChatDependencies | None = None
_linking_deps: LinkingDependencies | None = None
_pool: NullConnectionPool | None = None
_max_client: MaxClient | None = None
_gigachat: GigaChatClient | None = None
_platform: PlatformClient | None = None
_platform_reads: PlatformReads | None = None
_mcp: McpClient | None = None
_mcp_sessions = McpSessions()
_processed: ProcessedMessageStore | None = None


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()


def setup_runtime() -> None:
    global _chat_deps, _linking_deps, _pool, _max_client, _gigachat, _platform, _processed
    global _platform_reads, _mcp
    settings = get_settings()
    if not settings.database_url:
        _chat_deps = None
        _linking_deps = None
        return
    if not settings.max_webhook_secret.strip():
        raise RuntimeError("MAX_WEBHOOK_SECRET is required")

    _pool = NullConnectionPool(conninfo=settings.database_url, open=True)
    store = DialogStore(_pool)
    store.initialize()
    accounts = AccountStore(_pool)
    accounts.initialize()

    _processed = ProcessedMessageStore(_pool)
    _processed.initialize()

    documents = load_documents(knowledge_base_path())
    retriever = HybridRetriever(documents, FastembedEmbedder())
    _max_client = MaxClient(settings.max_bot_token)
    _gigachat = GigaChatClient(settings.gigachat_credentials)
    _platform = PlatformClient(settings.platform_api_base, settings.platform_service_token)
    _mcp = McpClient("http://127.0.0.1:8000/mcp", settings.mcp_token)
    _platform_reads = PlatformReads(_platform, _mcp)

    def _plant_context(chat_id: str, plant_id: str | None) -> str:
        assert _platform_reads is not None
        return load_plant_context(accounts, _platform_reads, chat_id, plant_id)

    def _plant_images(chat_id: str, plant_id: str | None) -> list[tuple[bytes, str]]:
        assert _platform_reads is not None
        return load_plant_images(accounts, _platform_reads, chat_id, plant_id)

    _chat_deps = ChatDependencies(
        load_window=store.load,
        append_window=store.append,
        search_documents=retriever.search,
        complete=_gigachat.complete,
        send_text=_max_client.send_text,
        send_action=_max_client.send_action,
        load_plant_context=_plant_context,
        load_plant_images=_plant_images,
    )

    def _answer(chat_id: str, text: str, plant_id: str | None = None) -> None:
        assert _chat_deps is not None
        _run_answer(_chat_deps, chat_id, text, plant_id=plant_id)

    _linking_deps = LinkingDependencies(
        accounts=accounts,
        platform=_platform_reads,
        send_text=lambda chat_id, text: _max_client.send_text(chat_id, text),
        answer=_answer,
    )


def teardown_runtime() -> None:
    global _chat_deps, _linking_deps, _pool, _max_client, _gigachat, _platform, _processed
    global _platform_reads, _mcp
    _chat_deps = None
    _linking_deps = None
    _processed = None
    if _max_client is not None:
        _max_client.close()
        _max_client = None
    if _gigachat is not None:
        _gigachat.close()
        _gigachat = None
    if _mcp is not None:
        _mcp.close()
        _mcp = None
    _platform_reads = None
    if _platform is not None:
        _platform.close()
        _platform = None
    if _pool is not None:
        _pool.close()
        _pool = None


def _run_answer(
    deps: ChatDependencies,
    chat_id: str,
    text: str,
    *,
    plant_id: str | None = None,
) -> None:
    deps.send_action(chat_id, "mark_seen")
    deps.send_action(chat_id, "typing_on")
    answer_user_message(deps, chat_id, text, plant_id=plant_id)


def process_incoming_text(chat_id: str, text: str, message_id: str | None = None) -> None:
    deps = _chat_deps
    if deps is None:
        logger.warning("chat runtime is not ready, skip message")
        return
    if message_id and _processed is not None:
        if not _processed.try_claim(message_id, chat_id):
            logger.info("skip duplicate message_id=%s chat_id=%s", message_id, chat_id)
            return
    try:
        _run_answer(deps, chat_id, text)
    except Exception:
        logger.exception("failed to answer chat_id=%s", chat_id)
        try:
            deps.send_text(chat_id, SERVICE_ERROR_REPLY)
        except Exception:
            logger.exception("failed to send fallback chat_id=%s", chat_id)


def process_bot_started(chat_id: str, start_payload: str | None) -> None:
    deps = _linking_deps
    if deps is None:
        logger.warning("linking runtime is not ready, skip bot_started")
        return
    try:
        handle_bot_started(deps, chat_id, start_payload)
    except Exception:
        logger.exception("failed bot_started chat_id=%s", chat_id)
        try:
            deps.send_text(chat_id, SERVICE_ERROR_REPLY)
        except Exception:
            logger.exception("failed to send bot_started fallback chat_id=%s", chat_id)


def platform_upstream() -> PlatformClient | None:
    return _platform


def mcp_access_token() -> str:
    return get_settings().mcp_token


def dispatch_mcp(payload: object, session_id: str | None):
    platform = _platform
    if platform is None:
        from app.infrastructure.mcp_server import McpHttpResult

        return McpHttpResult(503)
    return handle_mcp_payload(payload, platform, _mcp_sessions, session_id)


def drop_mcp_session(session_id: str) -> bool:
    return _mcp_sessions.drop(session_id)
