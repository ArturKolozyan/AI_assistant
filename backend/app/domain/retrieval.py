from __future__ import annotations

import math
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

RRF_K = 60
CANDIDATE_COUNT = 100
TOP_K = 3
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


_SELECTION_RE = re.compile(
    r"(?i)посади|посадк|подбер|подобр|подойд|подошл|"
    r"какие\s+растен|какие\s+вид|какие\s+кустар|какие\s+дерев"
)
_ASPECT_FOLLOWUP_RE = re.compile(
    r"(?i)полив|свет|тен[ьи]|солнц|сорт|школ|зим|летн|летом|зон|"
    r"почв|уход|обрез|влаг|засух|ветер|безопас|ядов"
)


def continues_previous_topic(question: str) -> bool:
    """Short follow-up, anaphora, or an aspect question without a new subject."""
    if needs_dialog_context(question):
        return True
    normalized = question.lower().replace("ё", "е")
    if _SELECTION_RE.search(normalized):
        return False
    return _ASPECT_FOLLOWUP_RE.search(normalized) is not None


def is_weak_question(question: str) -> bool:
    return not content_tokens(tokenize(question)) and not has_anaphora(question)


def previous_user_question(window: Sequence[dict[str, str]]) -> str:
    for turn in reversed(window):
        if turn.get("role") == "assistant":
            continue
        text = str(turn.get("text", "")).strip()
        if text:
            return text
    return ""


def build_search_query(
    question: str,
    window: Sequence[dict[str, str]],
    limit: int = QUERY_CONTEXT_CHARS,
    *,
    current_names_plants: bool = False,
) -> str:
    """Current question, plus only the previous user question for a short follow-up."""
    question = question.strip()
    if (
        not question
        or current_names_plants
        or not continues_previous_topic(question)
        or not window
    ):
        return question
    previous = previous_user_question(window)
    if not previous or previous == question:
        return question
    if len(previous) > limit:
        previous = previous[:limit].rstrip()
    return f"{previous} {question}".strip()


@dataclass(frozen=True)
class LexicalIndex:
    """Precomputed lexical corpus. Built once at process start, queried per message."""

    tokenized: tuple[tuple[str, ...], ...]
    token_sets: tuple[frozenset[str], ...]
    term_frequencies: tuple[Mapping[str, int], ...]
    doc_lengths: tuple[int, ...]
    avg_length: float
    doc_count: int
    df: Mapping[str, int]


def build_lexical_index(documents: Sequence[Sequence[str]]) -> LexicalIndex:
    tokenized = tuple(tuple(doc) for doc in documents)
    token_sets = tuple(frozenset(doc) for doc in tokenized)
    term_frequencies: list[dict[str, int]] = []
    doc_lengths: list[int] = []
    df: dict[str, int] = {}
    for doc in tokenized:
        tf: dict[str, int] = {}
        for token in doc:
            tf[token] = tf.get(token, 0) + 1
        term_frequencies.append(tf)
        doc_lengths.append(len(doc))
        for token in tf:
            df[token] = df.get(token, 0) + 1
    doc_count = len(tokenized)
    avg_length = (sum(doc_lengths) / doc_count) if doc_count else 0.0
    return LexicalIndex(
        tokenized=tokenized,
        token_sets=token_sets,
        term_frequencies=tuple(term_frequencies),
        doc_lengths=tuple(doc_lengths),
        avg_length=avg_length,
        doc_count=doc_count,
        df=df,
    )


def bm25_scores(
    query_tokens: Sequence[str],
    index: LexicalIndex,
    k1: float = BM25_K1,
    b: float = BM25_B,
) -> list[float]:
    if index.doc_count == 0:
        return []
    idf: dict[str, float] = {}
    for token in query_tokens:
        if token in idf:
            continue
        freq = index.df.get(token, 0)
        idf[token] = math.log(1 + (index.doc_count - freq + 0.5) / (freq + 0.5))
    scores: list[float] = []
    avg_length = index.avg_length or 1.0
    for doc_index, tf in enumerate(index.term_frequencies):
        length = index.doc_lengths[doc_index] or 1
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
