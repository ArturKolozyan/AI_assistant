from __future__ import annotations

import logging
from functools import lru_cache

from app.application.chat import ChatDependencies, answer_user_message
from app.infrastructure.config.settings import Settings
from app.infrastructure.dialog_store import DialogStore
from app.infrastructure.gigachat_api import GigaChatClient
from app.infrastructure.knowledge import knowledge_base_path, load_documents
from app.infrastructure.max_api import MaxClient

logger = logging.getLogger(__name__)

_chat_deps: ChatDependencies | None = None


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()


def setup_runtime() -> None:
    global _chat_deps
    settings = get_settings()
    if not settings.database_url:
        _chat_deps = None
        return
    store = DialogStore(settings.database_url)
    store.initialize()
    documents = load_documents(knowledge_base_path())
    max_client = MaxClient(settings.max_bot_token)
    gigachat = GigaChatClient(settings.gigachat_credentials)
    _chat_deps = ChatDependencies(
        load_window=store.load,
        save_window=store.save,
        list_documents=lambda: documents,
        complete=gigachat.complete,
        send_text=max_client.send_text,
    )


def teardown_runtime() -> None:
    global _chat_deps
    _chat_deps = None


def process_incoming_text(chat_id: str, text: str) -> None:
    deps = _chat_deps
    if deps is None:
        logger.warning("chat runtime is not ready, skip message")
        return
    try:
        answer_user_message(deps, chat_id, text)
    except Exception:
        logger.exception("failed to answer chat_id=%s", chat_id)
        try:
            deps.send_text(
                chat_id,
                "Сейчас не получилось собрать ответ. Напиши, пожалуйста, ещё раз.",
            )
        except Exception:
            logger.exception("failed to send fallback chat_id=%s", chat_id)
