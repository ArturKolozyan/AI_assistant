from __future__ import annotations

import re
from collections.abc import Sequence
from typing import Protocol

from app.domain.catalog import (
    PlantCatalog,
    PlantRecord,
    build_plant_records,
    fields_for_pack,
)
from app.domain.evidence import compact_evidence, format_plant_evidence
from app.domain.retrieval import (
    CANDIDATE_COUNT,
    LexicalIndex,
    bm25_scores,
    build_lexical_index,
    build_search_query,
    content_tokens,
    cosine_similarity,
    is_weak_question,
    ranked_identifiers,
    reciprocal_rank_fusion,
    tokenize,
)

EMBEDDING_MODEL = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
EMBEDDING_CHAR_LIMIT = 500
MIN_DENSE_COSINE = 0.22
TITLE_HIT_BOOST = 8.0
MIN_LEXICAL_SCORE = 6.0
MIN_TERM_OVERLAP = 2
# Soft fill for open hybrid: stop when compact evidence reaches this size.
OPEN_EVIDENCE_BUDGET = 2000
PLANT_EVIDENCE_BUDGET = 2000

_CYRILLIC_RE = re.compile(r"[А-Яа-яЁё]")
_LATIN_LINE_PREFIX = "**Латынь:**"
_morph = None


class Embedder(Protocol):
    def embed_passages(self, texts: Sequence[str]) -> list[list[float]]: ...

    def embed_query(self, text: str) -> list[float]: ...


def _analyzer():  # type: ignore[no-untyped-def]
    global _morph
    if _morph is None:
        import pymorphy3  # type: ignore[import-untyped]

        _morph = pymorphy3.MorphAnalyzer()
    return _morph


def latin_name(body: str) -> str:
    for line in body.splitlines():
        stripped = line.strip()
        if stripped.startswith(_LATIN_LINE_PREFIX):
            return stripped.removeprefix(_LATIN_LINE_PREFIX).strip()
    return ""


_SYNONYM_CANON = {
    "полить": "полив",
    "поливать": "полив",
    "поливают": "полив",
    "поливаю": "полив",
    "поливай": "полив",
    "поливая": "полив",
    "полила": "полив",
    "полили": "полив",
    "посадить": "сажать",
    "посадка": "сажать",
    "посажу": "сажать",
    "сажают": "сажать",
    "посадят": "сажать",
}


def normalize_token(token: str) -> list[str]:
    forms = {token}
    if _CYRILLIC_RE.search(token):
        lemma = str(_analyzer().parse(token)[0].normal_form)
        forms.add(lemma)
        for form in list(forms):
            if form in _SYNONYM_CANON:
                forms.add(_SYNONYM_CANON[form])
        if token in _SYNONYM_CANON:
            forms.add(_SYNONYM_CANON[token])
    return list(forms)


def stem_tokens(tokens: Sequence[str]) -> list[str]:
    normalized: list[str] = []
    for token in tokens:
        normalized.extend(normalize_token(token))
    return normalized


def document_tokens(title: str, body: str) -> list[str]:
    latin = latin_name(body)
    text = f"{title}\n{title}\n{latin}\n{latin}\n{body}"
    return stem_tokens(content_tokens(tokenize(text)))


def embedding_text(title: str, body: str, limit: int = EMBEDDING_CHAR_LIMIT) -> str:
    text = f"{title}\n{body.strip()}"
    if len(text) > limit:
        return text[:limit]
    return text


class FastembedEmbedder:
    def __init__(self, model_name: str = EMBEDDING_MODEL) -> None:
        from fastembed import TextEmbedding

        self._model = TextEmbedding(model_name=model_name, threads=1)

    def embed_passages(self, texts: Sequence[str]) -> list[list[float]]:
        return [[float(value) for value in vector.tolist()] for vector in self._model.embed(texts)]

    def embed_query(self, text: str) -> list[float]:
        vectors = list(self._model.embed([text]))
        if not vectors:
            return []
        return [float(value) for value in vectors[0].tolist()]


class HybridRetriever:
    def __init__(
        self,
        documents: list[tuple[str, str, str]],
        embedder: Embedder,
    ) -> None:
        self._documents = documents
        self._embedder = embedder
        self._identifiers = [path for path, _title, _body in documents]
        self._id_index = {path: index for index, path in enumerate(self._identifiers)}
        tokenized = [document_tokens(title, body) for _path, title, body in documents]
        self._lexical: LexicalIndex = build_lexical_index(tokenized)
        self._title_tokens = [
            frozenset(stem_tokens(content_tokens(tokenize(f"{title}\n{latin_name(body)}"))))
            for _path, title, body in documents
        ]
        passages = [embedding_text(title, body) for _path, title, body in documents]
        self._vectors = embedder.embed_passages(passages) if documents else []
        self._catalog = PlantCatalog(build_plant_records(documents))
        self._by_path = {path: (title, body) for path, title, body in documents}

    def search(
        self,
        question: str,
        window: Sequence[dict[str, str]],
    ) -> list[tuple[str, str]]:
        if is_weak_question(question) or not self._documents:
            return []
        named_now = self._catalog.names_specific_plant(question)
        query = build_search_query(
            question,
            window,
            current_names_plants=named_now,
        )
        plan = self._catalog.plan(query)
        if plan.mode in {"lookup", "filter"} and plan.plants:
            return self._pack_plants(plan.plants, plan.aspects)
        return self._open_hybrid(query)

    def _pack_plants(
        self,
        plants: Sequence[PlantRecord],
        aspects: Sequence[str],
    ) -> list[tuple[str, str]]:
        keep = fields_for_pack(aspects, len(plants))
        per = max(220, PLANT_EVIDENCE_BUDGET // max(1, len(plants)))
        fragments: list[tuple[str, str]] = []
        remaining = PLANT_EVIDENCE_BUDGET
        for plant in plants:
            limit = min(per, remaining)
            if plant.fields:
                body = format_plant_evidence(
                    plant.title, plant.fields, keep, limit
                )
            else:
                raw = self._by_path.get(plant.path, (plant.title, ""))[1]
                body = compact_evidence(plant.title, raw, limit)
            if not body:
                continue
            fragments.append((plant.title, body))
            remaining -= len(body)
            if remaining <= 0:
                for extra in plants[len(fragments) :]:
                    stub = (
                        f"## {extra.title}\n"
                        "(вид известен; в эту справку подробности не вошли)"
                    )
                    fragments.append((extra.title, stub))
                break
        return fragments

    def _open_hybrid(self, query: str) -> list[tuple[str, str]]:
        query_tokens = stem_tokens(content_tokens(tokenize(query)))
        if not query_tokens:
            return []
        lexical_scores = bm25_scores(query_tokens, self._lexical)
        query_set = set(query_tokens)
        for index, title_tokens in enumerate(self._title_tokens):
            title_hits = query_set & title_tokens
            if title_hits:
                lexical_scores[index] += TITLE_HIT_BOOST * len(title_hits)
            overlap = query_set & self._lexical.token_sets[index]
            if (
                not title_hits
                and len(overlap) < MIN_TERM_OVERLAP
                and lexical_scores[index] < MIN_LEXICAL_SCORE
            ):
                lexical_scores[index] = 0.0
        lexical = ranked_identifiers(
            self._identifiers,
            lexical_scores,
            CANDIDATE_COUNT,
        )
        if not lexical:
            return []

        query_vector = self._embedder.embed_query(query)
        dense_scores = [0.0] * len(self._identifiers)
        for path in lexical:
            index = self._id_index[path]
            score = cosine_similarity(query_vector, self._vectors[index])
            if score >= MIN_DENSE_COSINE:
                dense_scores[index] = score
        dense = ranked_identifiers(self._identifiers, dense_scores, CANDIDATE_COUNT)

        title_scores = [0.0] * len(self._identifiers)
        for path in lexical:
            index = self._id_index[path]
            title_scores[index] = float(len(query_set & self._title_tokens[index]))
        title_ranked = ranked_identifiers(self._identifiers, title_scores, CANDIDATE_COUNT)

        fused = reciprocal_rank_fusion([title_ranked, lexical, dense])
        return self._fill_budget(fused, OPEN_EVIDENCE_BUDGET)

    def _fill_budget(
        self,
        ordered_paths: Sequence[str],
        budget: int,
    ) -> list[tuple[str, str]]:
        fragments: list[tuple[str, str]] = []
        remaining = budget
        for path in ordered_paths:
            item = self._by_path.get(path)
            if item is None:
                continue
            title, body = item
            piece = compact_evidence(title, body, remaining)
            if not piece:
                continue
            fragments.append((title, piece))
            remaining -= len(piece)
            if remaining <= 0:
                break
        return fragments
