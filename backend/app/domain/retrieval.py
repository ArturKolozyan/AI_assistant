from __future__ import annotations

import math
import re
from collections.abc import Sequence

RRF_K = 60
CANDIDATE_COUNT = 100
TOP_K = 20
QUERY_CONTEXT_CHARS = 800
BM25_K1 = 1.5
BM25_B = 0.75

_TOKEN_RE = re.compile(r"[0-9A-Za-zА-Яа-яЁё-]+", re.UNICODE)
_ANAPHORA_RE = re.compile(
    r"(?i)(?<![0-9A-Za-zА-Яа-яЁё-])("
    r"он|она|оно|они|его|её|ее|ему|ей|им|их|него|неё|нее|"
    r"этот|эта|это|эти|того|той|том|тем|ту|те|"
    r"такой|такая|такое|такие|правда"
    r")(?![0-9A-Za-zА-Яа-яЁё-])"
)

# Короткие служебные слова, которые сами по себе не должны
# подтягивать карточки из базы.
STOPWORDS = frozenset(
    {
        "а",
        "без",
        "бы",
        "был",
        "была",
        "были",
        "было",
        "быть",
        "в",
        "вам",
        "вас",
        "во",
        "вот",
        "все",
        "всего",
        "всех",
        "вы",
        "да",
        "для",
        "до",
        "его",
        "ее",
        "её",
        "если",
        "есть",
        "ещё",
        "еще",
        "же",
        "за",
        "и",
        "из",
        "или",
        "им",
        "их",
        "к",
        "как",
        "ко",
        "когда",
        "ли",
        "меня",
        "мне",
        "мой",
        "моя",
        "мы",
        "на",
        "над",
        "нам",
        "нас",
        "не",
        "него",
        "нее",
        "неё",
        "нет",
        "но",
        "ну",
        "о",
        "об",
        "он",
        "она",
        "они",
        "оно",
        "от",
        "по",
        "под",
        "при",
        "про",
        "с",
        "со",
        "так",
        "также",
        "то",
        "тоже",
        "том",
        "ту",
        "ты",
        "у",
        "уже",
        "чем",
        "чтобы",
        "что",
        "это",
        "этот",
        "эта",
        "эти",
        "я",
        "тебе",
        "тебя",
        "привет",
        "здравствуй",
        "здравствуйте",
        "здрасте",
        "добрый",
        "доброе",
        "доброго",
        "день",
        "утро",
        "вечер",
        "пока",
        "спасибо",
        "пожалуйста",
        "ок",
        "окей",
        "хорошо",
        "ладно",
        "ага",
        "угу",
        "дела",
        "дел",
    }
)


def tokenize(text: str) -> list[str]:
    return [token.lower() for token in _TOKEN_RE.findall(text)]


def content_tokens(tokens: Sequence[str]) -> list[str]:
    return [token for token in tokens if token not in STOPWORDS and len(token) > 1]


def has_anaphora(text: str) -> bool:
    return _ANAPHORA_RE.search(text) is not None


def needs_dialog_context(question: str) -> bool:
    tokens = content_tokens(tokenize(question))
    return len(tokens) <= 1 or has_anaphora(question)


def is_weak_question(question: str) -> bool:
    return not content_tokens(tokenize(question)) and not has_anaphora(question)


def build_search_query(
    question: str,
    window: Sequence[dict[str, str]],
    limit: int = QUERY_CONTEXT_CHARS,
) -> str:
    question = question.strip()
    if not question or not needs_dialog_context(question) or not window:
        return question
    parts: list[str] = []
    size = 0
    for turn in reversed(window):
        text = str(turn.get("text", "")).strip()
        if not text:
            continue
        remaining = limit - size
        if remaining <= 0:
            break
        if len(text) > remaining:
            text = text[:remaining]
        parts.append(text)
        size += len(text)
        if size >= limit:
            break
    if not parts:
        return question
    return (" ".join(reversed(parts)) + " " + question).strip()


def bm25_scores(
    query_tokens: Sequence[str],
    documents: Sequence[Sequence[str]],
    k1: float = BM25_K1,
    b: float = BM25_B,
) -> list[float]:
    if not documents:
        return []
    doc_count = len(documents)
    avg_length = sum(len(doc) for doc in documents) / doc_count
    df: dict[str, int] = {}
    for doc in documents:
        for token in set(doc):
            df[token] = df.get(token, 0) + 1
    idf: dict[str, float] = {}
    for token in query_tokens:
        if token in idf:
            continue
        freq = df.get(token, 0)
        idf[token] = math.log(1 + (doc_count - freq + 0.5) / (freq + 0.5))
    scores: list[float] = []
    for doc in documents:
        length = len(doc) or 1
        tf: dict[str, int] = {}
        for token in doc:
            tf[token] = tf.get(token, 0) + 1
        score = 0.0
        for token in query_tokens:
            term_freq = tf.get(token, 0)
            if term_freq == 0:
                continue
            denom = term_freq + k1 * (1 - b + b * length / avg_length)
            score += idf[token] * (term_freq * (k1 + 1) / denom)
        scores.append(score)
    return scores


def ranked_identifiers(
    identifiers: Sequence[str],
    scores: Sequence[float],
    limit: int = CANDIDATE_COUNT,
) -> list[str]:
    order = sorted(
        range(len(identifiers)),
        key=lambda index: (-scores[index], identifiers[index]),
    )
    ranked: list[str] = []
    for index in order:
        if scores[index] <= 0:
            break
        ranked.append(identifiers[index])
        if len(ranked) >= limit:
            break
    return ranked


def cosine_similarity(left: Sequence[float], right: Sequence[float]) -> float:
    if len(left) != len(right) or not left:
        return 0.0
    dot = 0.0
    left_norm = 0.0
    right_norm = 0.0
    for i, value in enumerate(left):
        other = right[i]
        dot += value * other
        left_norm += value * value
        right_norm += other * other
    if left_norm <= 0 or right_norm <= 0:
        return 0.0
    return dot / math.sqrt(left_norm * right_norm)


def reciprocal_rank_fusion(
    rankings: Sequence[Sequence[str]],
    k: int = RRF_K,
) -> list[str]:
    scores: dict[str, float] = {}
    for ranking in rankings:
        for rank, identifier in enumerate(ranking, start=1):
            scores[identifier] = scores.get(identifier, 0.0) + 1.0 / (k + rank)
    return sorted(scores, key=lambda identifier: (-scores[identifier], identifier))


def select_top_documents(
    documents: Sequence[tuple[str, str, str]],
    identifiers: Sequence[str],
    limit: int = TOP_K,
) -> list[tuple[str, str]]:
    by_path = {path: (title, body) for path, title, body in documents}
    fragments: list[tuple[str, str]] = []
    for path in identifiers:
        item = by_path.get(path)
        if item is None:
            continue
        fragments.append(item)
        if len(fragments) >= limit:
            break
    return fragments
