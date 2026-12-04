from __future__ import annotations

import logging
from functools import lru_cache

from app.application.chat import SERVICE_ERROR_REPLY, ChatDependencies, answer_user_message
from app.infrastructure.config.settings import Settings
from app.infrastructure.dialog_store import DialogStore
from app.infrastructure.gigachat_api import GigaChatClient
from app.infrastructure.knowledge import knowledge_base_path, load_documents
from app.infrastructure.max_api import MaxClient
from app.infrastructure.retrieval import FastembedEmbedder, HybridRetriever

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
    retriever = HybridRetriever(documents, FastembedEmbedder())
    max_client = MaxClient(settings.max_bot_token)
    gigachat = GigaChatClient(settings.gigachat_credentials)
    _chat_deps = ChatDependencies(
        load_window=store.load,
        append_window=store.append,
        search_documents=retriever.search,
        complete=gigachat.complete,
        send_text=max_client.send_text,
        send_action=max_client.send_action,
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
        deps.send_action(chat_id, "mark_seen")
        deps.send_action(chat_id, "typing_on")
        answer_user_message(deps, chat_id, text)
    except Exception:
        logger.exception("failed to answer chat_id=%s", chat_id)
        try:
            deps.send_text(chat_id, SERVICE_ERROR_REPLY)
        except Exception:
            logger.exception("failed to send fallback chat_id=%s", chat_id)
