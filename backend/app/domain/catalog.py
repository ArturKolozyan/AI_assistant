from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass

from app.domain.evidence import extract_passport_fields

_SPLIT_RE = re.compile(r"\s+(?:и|/|,|;)\s+|\s*/\s*")
_SPACE_RE = re.compile(r"\s+")
_NON_WORD_RE = re.compile(r"[^0-9A-Za-zА-Яа-яЁё-]+", re.UNICODE)

# Cues in the question → passport fields to keep in evidence.
ASPECT_FIELDS: dict[str, tuple[str, ...]] = {
    "полив": ("Полив",),
    "сухо": ("Полив",),
    "засух": ("Полив",),
    "вода": ("Полив",),
    "свет": ("Свет",),
    "тень": ("Свет",),
    "солнц": ("Свет",),
    "ветер": ("Ветер и морская соль", "Ветер"),
    "соль": ("Ветер и морская соль", "Ветер"),
    "морс": ("Ветер и морская соль", "Ветер"),
    "норд": ("Ветер и морская соль", "Ветер"),
    "почв": ("Почва",),
    "сажа": ("Можно сажать", "Только точечно", "Нет зональной оценки", "Применение"),
    "посад": ("Можно сажать", "Только точечно", "Нет зональной оценки", "Применение"),
    "зон": ("Можно сажать", "Только точечно", "Нет зональной оценки"),
    "район": ("Можно сажать", "Только точечно", "Нет зональной оценки"),
    "школ": ("Безопасность", "Приказы и перечни", "Общие правила"),
    "детск": ("Безопасность", "Приказы и перечни"),
    "ядов": ("Безопасность",),
    "колюч": ("Безопасность",),
    "безопас": ("Безопасность", "Приказы и перечни"),
    "инваз": ("Приказы и перечни", "Общие правила"),
}

# Without named plants, these cues mean "filter the catalog", not open RAG.
FILTER_CUES = (
    "море",
    "набереж",
    "побереж",
    "солен",
    "норд",
    "ветер",
    "засух",
    "сухо",
    "тень",
    "солнц",
    "школ",
    "детск",
    "двор",
    "улиц",
    "склон",
    "балк",
    "сажа",
    "посад",
    "подошл",
    "подойд",
    "можно ли",
)

_GENERIC_NAME_WORDS = frozenset(
    {
        "дерево",
        "формы",
        "только",
        "сорта",
        "сорт",
        "виды",
        "видов",
        "декоративные",
        "обыкновенный",
        "обыкновенная",
        "устойчивые",
        "близкие",
        "местных",
        "японская",
        "восточный",
        "культивары",
        "cultivars",
    }
)


DEFAULT_FIELDS = (
    "Латынь",
    "Группа",
    "Свет",
    "Полив",
    "Ветер и морская соль",
    "Ветер",
    "Почва",
    "Применение",
    "Можно сажать",
    "Только точечно",
    "Безопасность",
    "Особенности",
)


@dataclass(frozen=True)
class PlantRecord:
    path: str
    title: str
    latin: str
    fields: dict[str, str]
    aliases: tuple[str, ...]


@dataclass(frozen=True)
class CatalogPlan:
    mode: str  # lookup | filter | open
    plants: tuple[PlantRecord, ...]
    aspects: tuple[str, ...]


def _norm(text: str) -> str:
    text = text.lower().replace("ё", "е")
    text = _NON_WORD_RE.sub(" ", text)
    return _SPACE_RE.sub(" ", text).strip()


def _soft_token_match(alias: str, token: str) -> bool:
    if alias == token:
        return True
    if len(alias) < 4 or len(token) < 4:
        return False
    if token.startswith(alias):
        return True
    # A short word must not match a longer name just because it is its prefix.
    if alias.startswith(token) and len(alias) - len(token) <= 2:
        return True
    # Same 4-char prefix covers many Russian inflections without a stemmer.
    return alias[:4] == token[:4] and abs(len(alias) - len(token)) <= 3


def _alias_in_text(alias: str, hay: str) -> bool:
    parts = alias.split()
    tokens = hay.split()
    if not parts or not tokens:
        return False
    width = len(parts)
    for start in range(len(tokens) - width + 1):
        if all(_soft_token_match(parts[offset], tokens[start + offset]) for offset in range(width)):
            return True
    return False


def _alias_parts(title: str, latin: str) -> list[str]:
    parts: list[str] = []
    for chunk in _SPLIT_RE.split(title):
        chunk = chunk.strip()
        if chunk:
            parts.append(chunk)
    if title.strip() and title.strip() not in parts:
        parts.append(title.strip())
    if latin:
        for piece in re.split(r"[/,;]+", latin):
            piece = piece.strip()
            if piece:
                parts.append(piece)
                tokens = piece.split()
                if len(tokens) >= 2:
                    parts.append(" ".join(tokens[:2]))
    # Single words help match Russian inflected forms without a stemmer.
    for part in list(parts):
        for word in part.split():
            if len(_norm(word)) >= 4:
                parts.append(word)
    # Prefer longer aliases first when matching.
    uniq: list[str] = []
    seen: set[str] = set()
    for part in sorted(parts, key=len, reverse=True):
        key = _norm(part)
        if len(key) < 3 or key in seen:
            continue
        seen.add(key)
        uniq.append(part)
    return uniq


def build_plant_records(
    documents: Sequence[tuple[str, str, str]],
) -> list[PlantRecord]:
    records: list[PlantRecord] = []
    for path, title, body in documents:
        if not path.replace("\\", "/").startswith("plants/"):
            continue
        fields = {name: value for name, value in extract_passport_fields(body)}
        latin = fields.get("Латынь", "")
        if not latin:
            for line in body.splitlines():
                if line.strip().startswith("**Латынь:**"):
                    latin = line.split(":", 1)[1].replace("**", "").strip()
                    fields.setdefault("Латынь", latin)
                    break
        aliases = tuple(_alias_parts(title, latin))
        records.append(
            PlantRecord(
                path=path,
                title=title,
                latin=latin,
                fields=fields,
                aliases=aliases,
            )
        )
    return records


def detect_aspects(question: str) -> tuple[str, ...]:
    q = question.lower().replace("ё", "е")
    names: list[str] = []
    seen: set[str] = set()
    for cue, fields in ASPECT_FIELDS.items():
        if cue in q:
            for name in fields:
                if name not in seen:
                    seen.add(name)
                    names.append(name)
    return tuple(names)


def _wants_filter(question: str) -> bool:
    q = question.lower().replace("ё", "е")
    return any(cue in q for cue in FILTER_CUES)



def _filter_token_match(left: str, right: str) -> bool:
    if _soft_token_match(left, right) or _soft_token_match(right, left):
        return True
    # 3-char stem covers short Russian forms like соли/соль, моря/море.
    return len(left) >= 3 and len(right) >= 3 and left[:3] == right[:3]


class PlantCatalog:
    def __init__(self, records: Sequence[PlantRecord]) -> None:
        self.records = list(records)
        self._by_path = {item.path: item for item in self.records}
        # longest alias first for scanning
        pairs: list[tuple[str, PlantRecord]] = []
        for record in self.records:
            for alias in record.aliases:
                pairs.append((_norm(alias), record))
        pairs.sort(key=lambda item: len(item[0]), reverse=True)
        self._alias_pairs = pairs

    def names_specific_plant(self, text: str) -> bool:
        """True when the question names a plant, not a generic catalog word."""
        hay = _norm(text)
        if not hay:
            return False
        for alias, _record in self._alias_pairs:
            if alias in _GENERIC_NAME_WORDS:
                continue
            if _alias_in_text(alias, hay):
                return True
        return False

    def resolve_named(self, text: str) -> list[PlantRecord]:
        hay = _norm(text)
        if not hay:
            return []
        found: list[PlantRecord] = []
        seen: set[str] = set()
        for alias, record in self._alias_pairs:
            if record.path in seen or alias in _GENERIC_NAME_WORDS:
                continue
            if not _alias_in_text(alias, hay):
                continue
            seen.add(record.path)
            found.append(record)
        return found

    def filter_by_question(self, question: str) -> list[PlantRecord]:
        q_norm = _norm(question)
        q_tokens = [token for token in q_norm.split() if len(token) > 2]
        if not q_tokens:
            return []
        scored: list[tuple[float, PlantRecord]] = []
        for record in self.records:
            blob = _norm(
                " ".join(
                    [
                        record.title,
                        record.latin,
                        " ".join(record.fields.values()),
                    ]
                )
            )
            blob_tokens = blob.split()
            overlap = 0
            for qt in q_tokens:
                if any(_filter_token_match(qt, bt) for bt in blob_tokens):
                    overlap += 1
            if overlap == 0:
                continue
            score = float(overlap)
            # Prefer plants whose condition fields mention coastal/wind cues.
            for cue in ("мор", "солен", "сол", "норд", "ветер", "засух", "школ"):
                if cue in q_norm and cue in blob:
                    score += 1.5
            if score >= 2.0:
                scored.append((score, record))
        scored.sort(key=lambda item: (-item[0], item[1].title))
        return [record for _score, record in scored]

    def plan(self, question: str) -> CatalogPlan:
        aspects = detect_aspects(question)
        named = self.resolve_named(question)
        if named:
            return CatalogPlan(mode="lookup", plants=tuple(named), aspects=aspects)
        if _wants_filter(question):
            matched = self.filter_by_question(question)
            if matched:
                return CatalogPlan(
                    mode="filter",
                    plants=tuple(matched),
                    aspects=aspects,
                )
        return CatalogPlan(mode="open", plants=(), aspects=aspects)


def fields_for_pack(aspects: Sequence[str], plant_count: int) -> tuple[str, ...]:
    if aspects:
        return tuple(aspects)
    if plant_count >= 6:
        return (
            "Свет",
            "Полив",
            "Ветер и морская соль",
            "Можно сажать",
            "Безопасность",
        )
    return DEFAULT_FIELDS
