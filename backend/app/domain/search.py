from __future__ import annotations

import re

_TOKEN = re.compile(r"[а-яёa-z0-9]+", re.IGNORECASE)


def tokenize(text: str) -> list[str]:
    return [token.lower().replace("ё", "е") for token in _TOKEN.findall(text)]


def score_document(query: str, title: str, body: str) -> int:
    terms = [term for term in tokenize(query) if len(term) > 1]
    if not terms:
        return 0
    title_norm = title.lower().replace("ё", "е")
    body_norm = body.lower().replace("ё", "е")
    haystack = title_norm + "\n" + body_norm
    score = 0
    for term in terms:
        if term in title_norm:
            score += 8
        score += haystack.count(term)
    return score


def pick_documents(
    query: str,
    documents: list[tuple[str, str, str]],
    *,
    limit: int = 6,
    min_score: int = 2,
) -> list[tuple[str, str]]:
    ranked = []
    for path, title, body in documents:
        points = score_document(query, title, body)
        if points >= min_score:
            ranked.append((points, path, title, body))
    ranked.sort(key=lambda item: (-item[0], item[1]))
    return [(title, body) for _points, _path, title, body in ranked[:limit]]
