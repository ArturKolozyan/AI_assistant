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
    "море": ("Ветер и морская соль", "Ветер"),
    "моря": ("Ветер и морская соль", "Ветер"),
    "морю": ("Ветер и морская соль", "Ветер"),
    "морем": ("Ветер и морская соль", "Ветер"),
    "набереж": ("Ветер и морская соль", "Ветер"),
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
    "обрез": ("Особенности", "Применение"),
    "желт": ("Особенности",),
    "хлороз": ("Особенности",),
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

    def match_names(
        self,
        text: str,
        extra_forms: dict[str, str] | None = None,
    ) -> list[PlantRecord]:
        """Plants whose names are close to words in the question, including unusual forms."""
        hay = _norm(text)
        if not hay:
            return []
        blocked = _NAME_SKIP | _GENERIC_NAME_WORDS
        forms: list[str] = []
        seen_forms: set[str] = set()
        for token in hay.split():
            candidates = [token]
            if extra_forms and token in extra_forms:
                candidates.append(_norm(extra_forms[token]))
            for form in candidates:
                if form in blocked or len(form) < 3 or form in seen_forms:
                    continue
                seen_forms.add(form)
                forms.append(form)
        matched: list[tuple[float, PlantRecord, frozenset[str]]] = []
        hits_by_form: dict[str, set[str]] = {form: set() for form in forms}
        for record in self.records:
            names = plant_name_tokens(record.title, record.latin)
            best = 0.0
            hit_forms: set[str] = set()
            for form in forms:
                score = max((name_similarity(form, name) for name in names), default=0.0)
                if score >= 0.74:
                    hit_forms.add(form)
                    hits_by_form[form].add(record.path)
                    best = max(best, score)
            if hit_forms:
                matched.append((best, record, frozenset(hit_forms)))
        if not matched:
            return []
        narrowed: set[str] = set()
        for form, paths in hits_by_form.items():
            if len(paths) < 2:
                continue
            for other, other_paths in hits_by_form.items():
                if other == form or not other_paths:
                    continue
                if other_paths < paths:
                    narrowed.update(paths - other_paths)
        kept = [item for item in matched if item[1].path not in narrowed]
        if not kept:
            kept = matched
        kept.sort(key=lambda item: (-item[0], item[1].title))
        top = kept[0][0]
        return [record for score, record, _hits in kept if score >= top - 0.05]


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


_NAME_SKIP = frozenset(
    {
        "дерево",
        "деревья",
        "формы",
        "форма",
        "только",
        "сорта",
        "сорт",
        "виды",
        "видов",
        "вид",
        "декоративные",
        "декоративная",
        "декоративный",
        "обыкновенный",
        "обыкновенная",
        "обыкновенные",
        "устойчивые",
        "близкие",
        "местных",
        "местные",
        "культивары",
        "cultivars",
        "кустарник",
        "кустарники",
        "кустарниковая",
        "кустарниковый",
        "кустарниковое",
        "хвойные",
        "лиана",
        "лианы",
        "растение",
        "растения",
        "полив",
        "полива",
        "поливе",
        "поливом",
        "поливу",
        "полить",
        "поливать",
        "поливают",
        "также",
        "включая",
        "группа",
        "другие",
        "проектом",
        "роды",
        "уточнять",
        "чаще",
        "species",
        "syn",
        "var",
        "subsp",
        "spp",
        "почвопокровный",
        "почвопокровные",
        "комнатный",
        "комнатная",
        "комнатные",
        "горшке",
        "горшок",
        "горшка",
        "кашпо",
        "стерильный",
        "гибрид",
        "гибриды",
        "документированный",
        "документированные",
        "предпочтительно",
        "бесплодные",
        "мужские",
        "беспушовые",
        "беспушовые",
        "клоны",
        "исключена",
        "исключен",
        "адаптированные",
        "питомниковые",
        "стелющиеся",
        "как",
        "или",
        "для",
        "при",
        "без",
    }
)


_INFLECTION_ENDINGS = frozenset(
    {
        "а",
        "я",
        "у",
        "ю",
        "е",
        "о",
        "ы",
        "и",
        "ой",
        "ей",
        "ом",
        "ем",
        "ам",
        "ям",
        "ами",
        "ями",
        "ах",
        "ях",
        "ов",
        "ев",
        "ью",
        "ья",
        "ье",
        "ьи",
        "ого",
        "его",
        "ому",
        "ему",
        "ым",
        "им",
        "ых",
        "их",
        "ую",
        "юю",
        "ая",
        "яя",
        "ое",
        "ее",
        "ые",
        "ие",
    }
)


_DIMINUTIVE_SUFFIXES = (
    "енька",
    "онька",
    "очка",
    "ечка",
    "ушка",
    "юшка",
    "чик",
    "щик",
    "ица",
    "ик",
    "ок",
    "ек",
    "ка",
    "це",
    "цо",
)

_NAME_SPLIT_RE = re.compile(r"\s+(?:и|/|,|;)\s+|\s*/\s*|[,;/()]")


def _edit_distance(left: str, right: str) -> int:
    if left == right:
        return 0
    if not left:
        return len(right)
    if not right:
        return len(left)
    previous = list(range(len(right) + 1))
    for i, left_char in enumerate(left, start=1):
        current = [i]
        for j, right_char in enumerate(right, start=1):
            current.append(
                min(
                    previous[j] + 1,
                    current[j - 1] + 1,
                    previous[j - 1] + (left_char != right_char),
                )
            )
        previous = current
    return previous[-1]


def _bigrams(text: str) -> list[str]:
    padded = f"^{text}$"
    return [padded[index : index + 2] for index in range(len(padded) - 1)]


def _dice(left: str, right: str) -> float:
    left_grams = _bigrams(left)
    right_grams = _bigrams(right)
    if not left_grams or not right_grams:
        return 0.0
    left_counts: dict[str, int] = {}
    right_counts: dict[str, int] = {}
    for gram in left_grams:
        left_counts[gram] = left_counts.get(gram, 0) + 1
    for gram in right_grams:
        right_counts[gram] = right_counts.get(gram, 0) + 1
    overlap = 0
    for gram, count in left_counts.items():
        overlap += min(count, right_counts.get(gram, 0))
    return 2 * overlap / (len(left_grams) + len(right_grams))


def _diminutive_bases(token: str) -> list[str]:
    bases = [token]
    for suffix in _DIMINUTIVE_SUFFIXES:
        if token.endswith(suffix) and len(token) - len(suffix) >= 3:
            bases.append(token[: -len(suffix)])
            break
    return bases


def plant_name_tokens(title: str, latin: str) -> tuple[str, ...]:
    """Name words of one card, without group and habitat words."""
    words: list[str] = []
    seen: set[str] = set()

    def add(word: str) -> None:
        key = _norm(word)
        if len(key) < 3 or key in _NAME_SKIP or key in seen or key in _GENERIC_NAME_WORDS:
            return
        seen.add(key)
        words.append(key)

    for chunk in _NAME_SPLIT_RE.split(title):
        parts = [part for part in _norm(chunk).split() if part]
        if not parts:
            continue
        head = parts[0]
        if head in _NAME_SKIP or head in _GENERIC_NAME_WORDS:
            if len(parts) > 1:
                add(parts[1])
        else:
            add(head)
        for part in parts[1:]:
            if part in {"в", "как", "на"}:
                break
            add(part)
    for piece in re.split(r"[/,;]+", latin):
        for word in _norm(piece).split():
            add(word)
    return tuple(words)


def name_similarity(token: str, name: str) -> float:
    token = _norm(token)
    name = _norm(name)
    if not token or not name:
        return 0.0
    best = 0.0
    for form in _diminutive_bases(token):
        if form == name:
            return 1.0
        if form != name and (name.startswith(form) or form.startswith(name)):
            shorter, longer = (form, name) if len(form) < len(name) else (name, form)
            remainder = longer[len(shorter):]
            if len(shorter) >= 3 and remainder in _INFLECTION_ENDINGS:
                best = max(best, 0.9)
        distance = _edit_distance(form, name)
        longest = max(len(form), len(name))
        if longest >= 5 and distance <= 1 and form[:1] == name[:1]:
            best = max(best, 0.84)
        elif (
            longest >= 6
            and distance <= 2
            and distance / longest <= 0.34
            and form[:1] == name[:1]
        ):
            best = max(best, 0.78)
        elif (
            longest == 4
            and distance <= 1
            and min(len(form), len(name)) >= 4
            and form[:1] == name[:1]
        ):
            best = max(best, 0.74)
    if best < 0.7:
        similarity = _dice(token, name)
        if similarity >= 0.55:
            best = max(best, similarity)
    return best
