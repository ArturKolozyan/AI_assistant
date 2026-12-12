from __future__ import annotations

import re
from collections.abc import Callable, Sequence
from typing import Protocol

from app.domain.catalog import (
    PlantCatalog,
    PlantRecord,
    build_plant_records,
    detect_aspects,
    fields_for_pack,
)
from app.domain.evidence import compact_evidence, format_plant_evidence
from app.domain.retrieval import (
    CANDIDATE_COUNT,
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
        if "-" in token:
            for part in token.split("-"):
                if len(part) > 1:
                    normalized.extend(normalize_token(part))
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



def _is_plant_path(path: str) -> bool:
    return path.replace("\\", "/").startswith("plants/")


def _split_general_sections(
    documents: list[tuple[str, str, str]],
) -> list[tuple[str, str, str]]:
    """Index each thematic section of a general text as its own document."""
    expanded: list[tuple[str, str, str]] = []
    for path, title, body in documents:
        if _is_plant_path(path):
            expanded.append((path, title, body))
            continue
        chunks: list[tuple[str, str]] = []
        heading = title
        current: list[str] = []
        saw_section = False
        for line in body.splitlines():
            if line.startswith("## "):
                saw_section = True
                chunks.append((heading, "\n".join(current).strip()))
                heading = line[3:].strip()
                current = []
                continue
            if line.startswith("# ") and not saw_section and not current:
                continue
            current.append(line)
        chunks.append((heading, "\n".join(current).strip()))
        chunks = [(item_title, item_body) for item_title, item_body in chunks if item_body]
        if not saw_section or len(chunks) <= 1:
            cleaned = "\n".join(
                line for line in body.splitlines() if not line.startswith("# ")
            ).strip()
            expanded.append((path, title, cleaned or body))
            continue
        for index, (item_title, item_body) in enumerate(chunks):
            expanded.append((f"{path}#{index}", item_title, item_body))
    return expanded


def _has_evidence_content(piece: str) -> bool:
    for line in piece.splitlines():
        stripped = line.strip()
        if stripped and not stripped.startswith("#"):
            return True
    return False


_SELECTION_RE = re.compile(
    r"(?i)посади|посадк|высад|подбер|подобр|подойд|подошл|"
    r"какие\s+(?:растен|вид|кустар|дерев|лиан)|"
    r"что\s+(?:можно\s+)?(?:посадить|сажать)"
)

_GROUP_CUES = (
    ("кустар", "кустарник"),
    ("дерев", "дерев"),
    ("лиан", "лиан"),
    ("почвопокров", "почвопокров"),
    ("многолет", "почвопокров"),
    ("плодов", "плодов"),
    ("хвой", "хвой"),
    ("комнат", "комнат"),
)



def _is_definition(question: str) -> bool:
    q = question.lower().replace("ё", "е")
    return bool(re.search(r"что такое|что это|кто такой|что значит", q))


def _is_timing(question: str) -> bool:
    q = question.lower().replace("ё", "е")
    return "когда" in q and any(cue in q for cue in ("саж", "посад", "сеять", "высаж"))


def _is_selection(question: str) -> bool:
    return _SELECTION_RE.search(question.lower().replace("ё", "е")) is not None


def _is_prohibition(question: str) -> bool:
    q = question.lower().replace("ё", "е")
    return any(cue in q for cue in ("нельзя", "запрещ", "инваз", "не стоит саж", "не надо саж"))


def _asks_indoor(question: str) -> bool:
    q = question.lower().replace("ё", "е")
    return any(cue in q for cue in ("комнат", "балкон", "горшк", "кадоч"))


def _asks_garden(question: str) -> bool:
    q = question.lower().replace("ё", "е")
    return "огород" in q or "плодов" in q


def _is_indoor_plant(record: PlantRecord) -> bool:
    group = record.fields.get("Группа", "").lower()
    return "комнат" in group or "кадоч" in group


def _question_groups(question: str) -> tuple[str, ...]:
    q = question.lower().replace("ё", "е")
    found: list[str] = []
    for cue, group in _GROUP_CUES:
        if cue in q and group not in found:
            found.append(group)
    return tuple(found)


def _field_blob(record: PlantRecord) -> str:
    parts = [record.title, record.fields.get("Группа", ""), *record.fields.values()]
    return " ".join(parts).lower()


def _listed_restricted(record: PlantRecord) -> bool:
    blob = _field_blob(record)
    return (
        "фигурирует в перечнях инвазивных" in blob
        or "новую посадку не рекомендуй" in blob
        or "считается неуместной" in blob
    )



_PLACE_CUES = (
    ("мысхако", "мысхако"),
    ("широкой балк", "широкая балка"),
    ("широкая балка", "широкая балка"),
    ("широкую балк", "широкая балка"),
    ("кирилловк", "кирилловка"),
    ("гайдук", "гайдук"),
    ("владимировк", "владимировка"),
    ("цемдолин", "цемдолина"),
    ("борисовк", "борисовка"),
    ("южн", "южн"),
    ("приморск", "приморск"),
    ("восточн", "восточн"),
)



def _asks_shade(question: str) -> bool:
    q = question.lower().replace("ё", "е")
    return bool(re.search(r"(?<![а-я])(тень|тени|тенью|полутен\w*)", q))


def _named_place(question: str) -> str:
    q = question.lower().replace("ё", "е")
    for cue, place in _PLACE_CUES:
        if cue in q:
            return place
    return ""


def _selection_score(record: PlantRecord, question: str) -> float:
    q = question.lower().replace("ё", "е")
    fields = record.fields
    wind = (fields.get("Ветер и морская соль") or fields.get("Ветер") or "").lower()
    watering = fields.get("Полив", "").lower()
    light = fields.get("Свет", "").lower()
    safety = fields.get("Безопасность", "").lower()
    application = fields.get("Применение", "").lower()
    score = 0.0
    sea = any(
        cue in q
        for cue in (
            "море", "моря", "морю", "морем", "морск", "набереж",
            "побереж", "соль", "солен", "солён", "солью",
        )
    )
    windy = any(cue in q for cue in ("норд", "ветер", "ветра", "ветру"))
    if sea or windy:
        if wind.startswith("очень высокая") or wind.startswith("высокая"):
            score += 5
        elif "условно высокая" in wind:
            score += 4
        elif "высокая" in wind:
            score += 3
        elif wind.startswith("условно") or "устойчив" in wind:
            score += 2
        elif wind:
            score += 0.5
        if any(bad in wind for bad in ("не первая", "защищен", "защищён", "низкая")):
            score -= 3
        sea_text = f"{wind} {application}"
        if sea and any(cue in sea_text for cue in ("сол", "мор", "набереж", "побереж")):
            score += 1.5
    if any(cue in q for cue in ("засух", "сухо", "без полив")):
        if watering.startswith("очень низкая"):
            score += 5
        elif watering.startswith("низкая") and "средн" not in watering:
            score += 4
        elif "низкая" in watering:
            score += 2
    if _asks_shade(q):
        shaded = light.startswith("полутень") or light.startswith("тень")
        if shaded or "полутень–тень" in light or "полутень-тень" in light:
            score += 5
        elif "тен" in light and not light.startswith("солнце"):
            score += 4
        elif "солнце–тень" in light or "солнце-тень" in light:
            score += 3
        elif "полутен" in light:
            score += 1
        else:
            score -= 2
    place = _named_place(q)
    if place:
        recommended = fields.get("Рекомендуется", "").lower()
        allowed = fields.get("Можно сажать", "").lower()
        point = fields.get("Только точечно", "").lower()
        missing = fields.get("Нет зональной оценки", "").lower()
        if place in recommended:
            score += 5
        elif place in allowed:
            score += 3
        elif place in point:
            score += 1
        if place in missing and place not in allowed and place not in recommended:
            score -= 2
    elif not any(cue in q for cue in (
        "море", "моря", "морю", "морем", "морск", "набереж", "побереж",
        "соль", "солен", "солён", "норд", "ветер", "засух", "сухо",
        "тень", "тени", "тенью", "полутен", "солнц", "школ", "детск", "двор",
    )):
        blob = _field_blob(record)
        if "устойчив" in blob:
            score += 1
        if "неумест" in blob or "растёт плохо" in blob or "растет плохо" in blob:
            score -= 4
    if "солнц" in q and "солнц" in light:
        score += 2
    if "двор" in q and "двор" in application:
        score += 2
    if "склон" in q and "склон" in application:
        score += 3
    fruit = "плодов" in fields.get("Группа", "").lower()
    if _asks_garden(q) and fruit and not _is_indoor_plant(record):
        score += 4
    if "школ" in q or "детск" in q:
        group = fields.get("Группа", "").lower()
        if "комнат" in group:
            score -= 5
        unsafe = ("ядовит", "недостаточно", "данных мало", "без проверки", "не запрещ")
        if any(bad in safety for bad in unsafe):
            score -= 4
        elif "дет" in safety or "школ" in safety:
            score -= 2
        else:
            score += 1
    if fields.get("Можно сажать") or fields.get("Рекомендуется"):
        score += 0.4
    if _listed_restricted(record):
        score -= 4
    return score


class HybridRetriever:
    def __init__(
        self,
        documents: list[tuple[str, str, str]],
        embedder: Embedder,
    ) -> None:
        self._embedder = embedder
        self._catalog = PlantCatalog(build_plant_records(documents))
        documents = _split_general_sections(documents)
        self._documents = documents
        self._identifiers = [path for path, _title, _body in documents]
        self._id_index = {path: index for index, path in enumerate(self._identifiers)}
        tokenized = [document_tokens(title, body) for _path, title, body in documents]
        self._lexical = build_lexical_index(tokenized)
        self._title_tokens = [
            frozenset(stem_tokens(content_tokens(tokenize(f"{title}\n{latin_name(body)}"))))
            for _path, title, body in documents
        ]
        passages = [embedding_text(title, body) for _path, title, body in documents]
        self._vectors = embedder.embed_passages(passages) if documents else []
        self._by_path = {path: (title, body) for path, title, body in documents}

    def search(
        self,
        question: str,
        window: Sequence[dict[str, str]],
    ) -> list[tuple[str, str]]:
        if is_weak_question(question) or not self._documents:
            return []
        named_now = bool(self._catalog.match_names(question, self._lemma_forms(question)))
        query = build_search_query(
            question,
            window,
            current_names_plants=named_now,
        )
        named = self._catalog.match_names(query, self._lemma_forms(query))
        aspects = detect_aspects(question) or detect_aspects(query)
        if named:
            packed = self._pack_plants(named, aspects)
            if _is_timing(question):
                season = self._render_path("season.md", 800)
                if season:
                    packed = [(self._by_path["season.md"][0], season), *packed]
            return packed
        return self._open_hybrid(query, aspects)

    def _lemma_forms(self, text: str) -> dict[str, str]:
        forms: dict[str, str] = {}
        for token in tokenize(text):
            if not _CYRILLIC_RE.search(token):
                continue
            parses = _analyzer().parse(token)
            noun_lemmas = [
                str(parse.normal_form)
                for parse in parses
                if "NOUN" in str(parse.tag) and parse.normal_form
            ]
            if token in noun_lemmas:
                continue
            chosen = ""
            for lemma in noun_lemmas:
                if lemma != token:
                    chosen = lemma
                    break
            if not chosen:
                lemma = str(parses[0].normal_form)
                if lemma and lemma != token:
                    chosen = lemma
            if chosen:
                forms[token] = chosen
        return forms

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
            if limit <= 0:
                break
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
        return fragments

    def _open_hybrid(
        self,
        query: str,
        aspects: Sequence[str],
    ) -> list[tuple[str, str]]:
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

        query_vector = self._embedder.embed_query(query)
        dense_scores = [0.0] * len(self._identifiers)
        for index, vector in enumerate(self._vectors):
            score = cosine_similarity(query_vector, vector)
            if score >= MIN_DENSE_COSINE:
                dense_scores[index] = score
        dense = ranked_identifiers(self._identifiers, dense_scores, CANDIDATE_COUNT)
        # Dense still scores the whole bank, but without a word hit or a plant name
        # a weak semantic neighbour is not enough to attach random texts.
        if not lexical:
            return []

        title_scores = [0.0] * len(self._identifiers)
        for index, title_tokens in enumerate(self._title_tokens):
            title_scores[index] = float(len(query_set & title_tokens))
        title_ranked = ranked_identifiers(self._identifiers, title_scores, CANDIDATE_COUNT)

        fused = reciprocal_rank_fusion([title_ranked, lexical, dense])
        nearest = self._nearest(fused, lexical_scores, dense_scores)
        # Keep the strongest word matches: dense ranks of unrelated plants
        # can otherwise push the topical text out of the short evidence.
        leaders = ranked_identifiers(self._identifiers, lexical_scores, 2)
        titled = [
            path
            for path in title_ranked
            if not _is_plant_path(path)
        ]
        anchored = self._anchor_sections(query)
        ordered: list[str] = []
        for path in [*anchored, *titled, *leaders, *nearest]:
            if path not in ordered:
                ordered.append(path)
            if len(ordered) >= 8:
                break
        if not _asks_indoor(query):
            ordered = [path for path in ordered if path != "indoor.md"] or ordered
            qlow = query.lower().replace("ё", "е")
            if any(cue in qlow for cue in ("кустар", "дерев", "обрез")):
                outdoor = []
                for path in ordered:
                    if _is_plant_path(path):
                        record = self._catalog._by_path.get(path)
                        if record is not None and _is_indoor_plant(record):
                            continue
                    outdoor.append(path)
                ordered = outdoor or ordered
        if not _asks_garden(query):
            ordered = [path for path in ordered if path != "garden.md"] or ordered
        if _is_prohibition(query):
            return self._pack_prohibition(query, ordered, aspects)
        if _is_selection(query):
            return self._pack_selection(query, ordered, aspects)
        if _is_definition(query) or _is_timing(query):
            ordered = [path for path in ordered if not _is_plant_path(path)]
        return self._fill_budget(ordered, OPEN_EVIDENCE_BUDGET, aspects)


    def _anchor_sections(self, query: str) -> list[str]:
        q = query.lower().replace("ё", "е")
        wanted: list[str] = []

        def want(predicate: Callable[[str, str], bool]) -> None:
            for path, title, _body in self._documents:
                if _is_plant_path(path):
                    continue
                if predicate(title.lower().replace("ё", "е"), path) and path not in wanted:
                    wanted.append(path)

        if "норд" in q:
            want(lambda title, path: "норд-ост" in title)
        if any(
            cue in q
            for cue in (
                "море", "моря", "морю", "морем", "морск",
                "набереж", "побереж", "соль", "солен", "солён",
            )
        ):
            want(lambda title, path: "море и соль" in title or "набереж" in title)
        if any(cue in q for cue in ("полив", "засух")) or ("лет" in q and "полив" in q):
            want(lambda title, path: "полив" in title or path == "watering.md")
        if "школ" in q or "детск" in q:
            want(lambda title, path: "школ" in title)
        if "двор" in q:
            want(lambda title, path: "двор" in title)
        if any(cue in q for cue in ("комнат", "балкон", "горшк")):
            want(lambda title, path: path == "indoor.md")
        if "огород" in q or "плодов" in q:
            want(lambda title, path: path == "garden.md")
        if _is_prohibition(q):
            want(lambda title, path: "инвазив" in title)
        if "склон" in q:
            want(lambda title, path: "склон" in title)
        if _is_timing(q):
            want(lambda title, path: path == "season.md")
        place = _named_place(q)
        if place:
            want(lambda title, path: path.startswith("zones.md") and place in title)
        return wanted

    def _nearest(
        self,
        ordered_paths: Sequence[str],
        lexical_scores: Sequence[float],
        dense_scores: Sequence[float],
    ) -> list[str]:
        """Keep the closest documents, not the whole ranked tail."""
        if not ordered_paths:
            return []
        best_dense = max(dense_scores) if dense_scores else 0.0
        kept: list[str] = []
        for path in ordered_paths:
            index = self._id_index[path]
            lexical = lexical_scores[index]
            dense = dense_scores[index]
            if lexical <= 0 and dense <= 0:
                continue
            if lexical <= 0 and best_dense > 0 and dense < best_dense - 0.08:
                continue
            kept.append(path)
            if len(kept) >= 6:
                break
        return kept

    def _render_path(
        self,
        path: str,
        limit: int,
        aspects: Sequence[str] = (),
        keep: Sequence[str] = (),
    ) -> str:
        item = self._by_path.get(path)
        if item is None or limit <= 0:
            return ""
        title, body = item
        record = self._catalog._by_path.get(path)
        if record is not None and record.fields:
            chosen = tuple(keep) if keep else (
                fields_for_pack(aspects, 1) if aspects else fields_for_pack((), 1)
            )
            piece = format_plant_evidence(title, record.fields, chosen, limit)
        else:
            piece = compact_evidence(title, body, limit)
        if not _has_evidence_content(piece):
            return ""
        return piece

    def _fill_budget(
        self,
        ordered_paths: Sequence[str],
        budget: int,
        aspects: Sequence[str] = (),
        keep_by_path: dict[str, tuple[str, ...]] | None = None,
    ) -> list[tuple[str, str]]:
        """Share the evidence budget so one long text cannot crowd out the rest."""
        prepared: list[tuple[str, str, str]] = []
        for path in ordered_paths:
            piece = self._render_path(
                path,
                budget,
                aspects,
                (keep_by_path or {}).get(path, ()),
            )
            if not piece:
                continue
            title = self._by_path[path][0]
            prepared.append((path, title, piece))
        if not prepared:
            return []

        limits: dict[str, int] = {}
        pending = [path for path, _title, _piece in prepared]
        natural = {path: piece for path, _title, piece in prepared}
        remaining = budget
        while pending:
            share = max(1, remaining // len(pending))
            short = [path for path in pending if len(natural[path]) <= share]
            if not short:
                for path in pending:
                    limits[path] = share
                break
            for path in short:
                limits[path] = len(natural[path])
                remaining -= len(natural[path])
                pending.remove(path)

        fragments: list[tuple[str, str]] = []
        used = 0
        for path, title, _piece in prepared:
            limit = limits.get(path, 0)
            if limit < 80 and len(natural[path]) > limit:
                continue
            piece = self._render_path(
                path,
                limit,
                aspects,
                (keep_by_path or {}).get(path, ()),
            )
            if not piece or used + len(piece) > budget:
                continue
            fragments.append((title, piece))
            used += len(piece)
        return fragments

    def _selection_keep(self, record: PlantRecord, question: str) -> tuple[str, ...]:
        q = question.lower().replace("ё", "е")
        keep: list[str] = ["Группа"]
        if any(
            cue in q
            for cue in (
                "море", "моря", "морю", "морем", "морск", "набереж",
                "побереж", "соль", "солен", "солён", "норд", "ветер",
            )
        ):
            keep.extend(["Ветер и морская соль", "Ветер"])
        if any(cue in q for cue in ("засух", "сухо", "полив")):
            keep.append("Полив")
        if _asks_shade(q) or "солнц" in q or "свет" in q:
            keep.append("Свет")
        if any(cue in q for cue in ("школ", "детск")):
            keep.append("Безопасность")
        if _named_place(q):
            keep.extend(["Можно сажать", "Рекомендуется", "Только точечно"])
        if _asks_indoor(q):
            keep.extend(["Свет", "Полив", "Особенности", "Заметка"])
        keep.append("Применение")
        if _listed_restricted(record):
            keep.append("Приказы и перечни")
        ordered: list[str] = []
        for name in keep:
            if name not in ordered:
                ordered.append(name)
        return tuple(ordered)

    def _select_plants(self, question: str, limit: int = 4) -> list[PlantRecord]:
        groups = _question_groups(question)
        indoor = _asks_indoor(question)
        garden = _asks_garden(question)
        scored: list[tuple[float, PlantRecord]] = []
        for record in self._catalog.records:
            group = record.fields.get("Группа", "").lower()
            if indoor and not _is_indoor_plant(record):
                continue
            if garden and not indoor and ("плодов" not in group or _is_indoor_plant(record)):
                continue
            if not indoor and groups and not any(item in group for item in groups):
                continue
            score = _selection_score(record, question)
            if indoor:
                scored.append((score, record))
                continue
            if score <= 0:
                continue
            scored.append((score, record))
        if not scored and groups and not indoor and not garden:
            for record in self._catalog.records:
                score = _selection_score(record, question)
                if score > 0:
                    scored.append((score, record))
        scored.sort(
            key=lambda item: (
                -item[0],
                0 if indoor and "комнат" in item[1].fields.get("Группа", "").lower() else 1,
                item[1].title,
            )
        )
        return [record for _score, record in scored[:limit]]

    def _pack_selection(
        self,
        query: str,
        ordered_paths: Sequence[str],
        aspects: Sequence[str],
    ) -> list[tuple[str, str]]:
        plants = self._select_plants(query)
        anchored = self._anchor_sections(query)
        general: list[str] = []
        source = anchored if anchored else list(ordered_paths)
        for path in source:
            if _is_plant_path(path) or path in general:
                continue
            if path == "indoor.md" and not _asks_indoor(query):
                continue
            if path == "garden.md" and not _asks_garden(query):
                continue
            general.append(path)
            if len(general) >= 2:
                break
        if not plants:
            q = query.lower().replace("ё", "е")
            if "школ" in q or "детск" in q:
                fallback = [path for path in ordered_paths if not _is_plant_path(path)]
                return self._fill_budget(
                    general or fallback,
                    OPEN_EVIDENCE_BUDGET,
                    aspects,
                )
            plant_paths = [path for path in ordered_paths if _is_plant_path(path)]
            paths = [*general, *plant_paths]
            return self._fill_budget(paths or list(ordered_paths), OPEN_EVIDENCE_BUDGET, aspects)

        general_budget = 700 if general else 0
        fragments = self._fill_budget(general, general_budget, aspects) if general else []
        used = sum(len(piece) for _title, piece in fragments)
        plant_budget = OPEN_EVIDENCE_BUDGET - used
        per = max(180, plant_budget // max(1, len(plants)))
        for plant in plants:
            if plant_budget <= 0:
                break
            limit = min(per, plant_budget)
            piece = format_plant_evidence(
                plant.title,
                plant.fields,
                self._selection_keep(plant, query),
                limit,
            ) if plant.fields else ""
            if not _has_evidence_content(piece):
                continue
            fragments.append((plant.title, piece))
            plant_budget -= len(piece)
        return fragments

    def _pack_prohibition(
        self,
        query: str,
        ordered_paths: Sequence[str],
        aspects: Sequence[str],
    ) -> list[tuple[str, str]]:
        general: list[str] = []
        anchored = self._anchor_sections(query)
        source = anchored if anchored else list(ordered_paths)
        for path in source:
            if _is_plant_path(path) or path in general:
                continue
            if path == "indoor.md" and not _asks_indoor(query):
                continue
            general.append(path)
            if len(general) >= 2:
                break
        fragments = self._fill_budget(general, 1100, aspects) if general else []
        used = sum(len(piece) for _title, piece in fragments)
        restricted = [record for record in self._catalog.records if _listed_restricted(record)]
        restricted.sort(
            key=lambda record: (
                0 if "фигурирует в перечнях инвазивных" in _field_blob(record) else 1,
                record.title,
            )
        )
        budget = OPEN_EVIDENCE_BUDGET - used
        if not restricted or budget <= 0:
            return fragments
        chosen = restricted[:3]
        per = max(240, budget // max(1, len(chosen)))
        for record in chosen:
            if budget <= 0:
                break
            limit = min(per, budget)
            piece = format_plant_evidence(
                record.title,
                record.fields,
                ("Группа", "Безопасность", "Заметка"),
                limit,
            ) if record.fields else ""
            low = piece.lower()
            if not _has_evidence_content(piece) or (
                "инвазив" not in low and "неумест" not in low and "не рекомендуй" not in low
            ):
                continue
            fragments.append((record.title, piece))
            budget -= len(piece)
        return fragments
