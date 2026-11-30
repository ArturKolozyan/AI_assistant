from __future__ import annotations

import re

_TOKEN = re.compile(r"[а-яёa-z0-9]+(?:-[а-яёa-z0-9]+)*", re.IGNORECASE)
_VOWELS = set("аеиоуыэюя")
_NAME_LINE = re.compile(
    r"^\*\*(латынь|синонимы|алиасы|aliases)\*\*\s*:\s*(.+)$",
    re.IGNORECASE | re.MULTILINE,
)
_PREFIX_MIN = 5
_MIN_STEM = 3
_TITLE_WEIGHT = 30
_NAME_WEIGHT = 20
_BODY_WEIGHT = 4
_BODY_REPEAT_CAP = 6
_SUFFIXES = (
    "иями",
    "аться",
    "иться",
    "ями",
    "ами",
    "иях",
    "иям",
    "его",
    "ого",
    "ему",
    "ому",
    "ими",
    "ыми",
    "ться",
    "ать",
    "ять",
    "ить",
    "еть",
    "уть",
    "ешь",
    "ишь",
    "ете",
    "ите",
    "ает",
    "яет",
    "ают",
    "яют",
    "уют",
    "ала",
    "яла",
    "ила",
    "ыла",
    "ало",
    "ило",
    "али",
    "или",
    "ях",
    "ям",
    "ие",
    "ые",
    "ое",
    "ая",
    "яя",
    "ую",
    "юю",
    "ою",
    "ею",
    "ий",
    "ый",
    "ой",
    "ей",
    "ов",
    "ев",
    "ом",
    "ем",
    "ам",
    "ах",
    "ью",
    "ию",
    "ия",
    "ья",
    "ье",
    "ть",
    "а",
    "я",
    "у",
    "ю",
    "о",
    "е",
    "ы",
    "и",
    "й",
    "ь",
)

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
        "вас",
        "вам",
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
        "еще",
        "ещё",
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
        "код",
        "когда",
        "кто",
        "ли",
        "меня",
        "мне",
        "можно",
        "мой",
        "моя",
        "мы",
        "напиши",
        "напишите",
        "написать",
        "на",
        "над",
        "нам",
        "нас",
        "не",
        "него",
        "нее",
        "неё",
        "нет",
        "ни",
        "них",
        "но",
        "ну",
        "нужно",
        "о",
        "об",
        "обо",
        "он",
        "она",
        "они",
        "оно",
        "от",
        "по",
        "под",
        "пожалуйста",
        "после",
        "при",
        "привет",
        "про",
        "просто",
        "программа",
        "python",
        "подскажи",
        "расскажи",
        "с",
        "сам",
        "себе",
        "скажи",
        "скрипт",
        "сделай",
        "сделайте",
        "со",
        "такой",
        "там",
        "тебе",
        "тебя",
        "то",
        "тоже",
        "только",
        "ты",
        "у",
        "уже",
        "функция",
        "хотел",
        "хотела",
        "хочу",
        "чем",
        "что",
        "чтобы",
        "это",
        "этот",
        "эта",
        "эти",
        "я",
    }
)

_FOLLOW_UP = frozenset(
    {
        "его",
        "ее",
        "её",
        "ей",
        "им",
        "их",
        "него",
        "нее",
        "неё",
        "ней",
        "нем",
        "нём",
        "ним",
        "них",
        "правда",
        "почему",
        "зачем",
        "так",
        "такая",
        "такие",
        "такое",
        "такой",
        "тем",
        "тех",
        "том",
        "тому",
        "того",
        "эта",
        "эти",
        "этих",
        "этим",
        "это",
        "этот",
        "этого",
        "этому",
        "этой",
    }
)

_GENERIC_WORDS = (
    "газон",
    "город",
    "дворе",
    "дворах",
    "двор",
    "дерево",
    "деревья",
    "деревьев",
    "дом",
    "дома",
    "жара",
    "зима",
    "климат",
    "комнатн",
    "куст",
    "кустарник",
    "кусты",
    "лето",
    "мороз",
    "море",
    "новороссийск",
    "огород",
    "ограничения",
    "парк",
    "полив",
    "поливать",
    "посадка",
    "посадок",
    "посадить",
    "почва",
    "применение",
    "район",
    "растение",
    "растения",
    "растений",
    "сад",
    "сажать",
    "солнце",
    "соль",
    "тень",
    "уход",
    "ухаживать",
    "улица",
    "улице",
    "улицы",
    "условия",
    "ветер",
    "вид",
    "вырастить",
    "выращивать",
    "зона",
    "цветок",
    "цветы",
    "школа",
    "трава",
)


def tokenize(text: str) -> list[str]:
    return [token.lower().replace("ё", "е") for token in _TOKEN.findall(text)]


def is_follow_up(question: str) -> bool:
    return any(token in _FOLLOW_UP for token in tokenize(question))


def build_search_query(question: str, window: list[dict[str, str]] | None = None) -> str:
    if window and is_follow_up(question):
        recent = " ".join(item.get("text", "") for item in window[-4:])
        return f"{recent}\n{question}"
    return question


def stem(token: str) -> str:
    word = token.lower().replace("ё", "е")
    if "-" in word:
        return "-".join(stem(part) for part in word.split("-") if part)
    if len(word) <= _MIN_STEM or not any(char in _VOWELS for char in word):
        return word
    current = _strip_suffix(word, min_len=2, max_len=8)
    return _strip_suffix(current, min_len=1, max_len=1)


def _strip_suffix(word: str, *, min_len: int, max_len: int) -> str:
    for suffix in _SUFFIXES:
        if not min_len <= len(suffix) <= max_len or not word.endswith(suffix):
            continue
        cut = word[: len(word) - len(suffix)]
        if len(cut) >= _MIN_STEM and any(char in _VOWELS for char in cut):
            return cut
    return word


STOPWORD_STEMS = frozenset(stem(word) for word in STOPWORDS if len(word) > 1)


def content_terms(text: str) -> list[str]:
    return [
        token
        for token in tokenize(text)
        if len(token) > 1 and token not in STOPWORDS and stem(token) not in STOPWORD_STEMS
    ]


def _query_stems(query: str) -> list[str]:
    terms: list[str] = []
    seen: set[str] = set()
    for token in content_terms(query):
        item = stem(token)
        if item not in seen:
            seen.add(item)
            terms.append(item)
    return terms


GENERIC_STEMS = frozenset(stem(word) for word in _GENERIC_WORDS)


def _stems(text: str) -> list[str]:
    return [stem(token) for token in tokenize(text) if len(token) > 1]


def _extra_names(body: str, path: str) -> str:
    parts: list[str] = []
    for match in _NAME_LINE.finditer(body):
        parts.append(match.group(2))
    if path:
        name = path.rsplit("/", 1)[-1]
        if name.lower().endswith(".md"):
            name = name[:-3]
        name = re.sub(r"^\d+-", "", name)
        parts.append(name.replace("-", " "))
    return "\n".join(parts)


def _term_matches(term: str, field_stem: str) -> bool:
    if term == field_stem:
        return True
    shorter, longer = (term, field_stem) if len(term) <= len(field_stem) else (field_stem, term)
    return len(shorter) >= _PREFIX_MIN and longer.startswith(shorter)


def _term_in(term: str, field: list[str]) -> bool:
    return any(_term_matches(term, item) for item in field)


def _fields(title: str, body: str, path: str) -> tuple[list[str], list[str], list[str]]:
    return _stems(title), _stems(_extra_names(body, path)), _stems(body)


def _term_hits_document(term: str, title: str, body: str, path: str) -> bool:
    title_stems, name_stems, body_stems = _fields(title, body, path)
    return _term_in(term, title_stems) or _term_in(term, name_stems) or _term_in(term, body_stems)


def score_document(query: str, title: str, body: str, path: str = "") -> int:
    terms = _query_stems(query)
    if not terms:
        return 0
    title_stems, name_stems, body_stems = _fields(title, body, path)
    score = 0
    for term in terms:
        if _term_in(term, title_stems):
            score += _TITLE_WEIGHT
        elif _term_in(term, name_stems):
            score += _NAME_WEIGHT
        hits = sum(1 for item in body_stems if _term_matches(term, item))
        if hits:
            score += _BODY_WEIGHT + min(_BODY_REPEAT_CAP, hits - 1)
    return score


def pick_documents(
    query: str,
    documents: list[tuple[str, str, str]],
    *,
    limit: int = 6,
    min_score: int = 4,
) -> list[tuple[str, str]]:
    terms = _query_stems(query)
    specific = [term for term in terms if term not in GENERIC_STEMS]
    ranked = []
    for path, title, body in documents:
        points = score_document(query, title, body, path)
        if points < min_score:
            continue
        if specific and not any(
            _term_hits_document(term, title, body, path) for term in specific
        ):
            continue
        ranked.append((points, path, title, body))
    ranked.sort(key=lambda item: (-item[0], item[1]))
    return [(title, body) for _points, _path, title, body in ranked[:limit]]
