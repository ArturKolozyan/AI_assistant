from __future__ import annotations

import re
from collections.abc import Sequence

_SENTENCE_RE = re.compile(r"(?<=[.!?])\s+")

# Whole sentences that only tell the editor what not to invent or where to look.
_DROP_SENTENCE = re.compile(
    r"(?i)^(?:"
    r"код зоны не выдумывай\.?"
    r"|так и скажи,?\s*не додумывай код зоны\.?"
    r"|смотри файл про ограничения\.?"
    r"|не выдумывай\b.*"
    r"|для советов по почве, поливу и обрезке\b.*"
    r"|сорт, срок созревания и устойчивость к зиме без источника не выдумывай\.?"
    r")$"
)

_CLAUSE_CUTS = (
    re.compile(r"(?i),?\s*сорт без источника не выдумывай"),
    re.compile(
        r"(?i),?\s*(?:сорт[^.!?]{0,60})?без источника[^.!?]{0,40}"
        r"не (?:называй|угадывай|расписывай)[^.!?]*"
    ),
    re.compile(r"(?i)\bне выдумывай\b[^.!?]*"),
    re.compile(r"(?i)\bне додумывай\b[^.!?]*"),
    re.compile(
        r"(?i)(?:,|\s+—|\s+-)?\s*(?:поэтому\s+)?"
        r"(?:в короткий совет «можно у школы»[^.!?]*"
        r"|не включай вид в совет «можно у школы»[^.!?]*"
        r"|вид без проверки не включай"
        r"|в короткий совет «для школы»[^.!?]*)"
    ),
    re.compile(
        r"(?i),?\s*а в короткий совет «можно у школы» вид без проверки не включай"
    ),
)


def strip_editor_notes(text: str) -> str:
    """Remove card instructions that the model otherwise repeats to the user."""
    if not text:
        return ""
    kept: list[str] = []
    for sentence in _SENTENCE_RE.split(text.strip()):
        piece = sentence.strip()
        if not piece or _DROP_SENTENCE.match(piece):
            continue
        for pattern in _CLAUSE_CUTS:
            piece = pattern.sub("", piece)
        piece = re.sub(r"\s+", " ", piece).strip(" \t,;:—-")
        if piece:
            kept.append(piece)
    return " ".join(kept)


_FIELD_RE = re.compile(r"^\*\*([^*]+):\*\*\s*(.*)$")

_PREFERRED = (
    "Латынь",
    "Группа",
    "Полив",
    "Свет",
    "Ветер",
    "Ветер и морская соль",
    "Почва",
    "Применение",
    "Особенности",
    "Заметка",
    "Нет зональной оценки",
    "Безопасность",
    "Приказы и перечни",
    "Общие правила",
)


def _clip(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text
    cut = text.rfind("\n", 0, limit)
    if cut < limit // 2:
        cut = limit
    return text[:cut].rstrip()


def extract_passport_fields(body: str) -> list[tuple[str, str]]:
    fields: list[tuple[str, str]] = []
    current: str | None = None
    chunks: list[str] = []
    for raw in body.splitlines():
        line = raw.strip()
        if not line:
            continue
        if line.startswith("#"):
            if current is not None:
                fields.append((current, " ".join(chunks).strip()))
                current, chunks = None, []
            continue
        match = _FIELD_RE.match(line)
        if match:
            if current is not None:
                fields.append((current, " ".join(chunks).strip()))
            current = match.group(1).strip()
            rest = match.group(2).strip()
            chunks = [rest] if rest else []
            continue
        if current is not None:
            chunks.append(line)
    if current is not None:
        fields.append((current, " ".join(chunks).strip()))
    return [(name, value) for name, value in fields if value]


def compact_evidence(title: str, body: str, limit: int | None = None) -> str:
    """Build an evidence block for the model from a KB document."""
    if limit is not None and limit <= 0:
        return ""
    fields = extract_passport_fields(body)
    lines = [f"## {title}"]
    if fields:
        preferred_rank = {name: index for index, name in enumerate(_PREFERRED)}
        fields.sort(key=lambda item: preferred_rank.get(item[0], 1000))
        for name, value in fields:
            value = strip_editor_notes(" ".join(value.split()))
            if not value:
                continue
            lines.append(f"{name}: {value}")
            draft = "\n".join(lines)
            if limit is not None and len(draft) >= limit:
                return _clip(draft, limit)
        joined = "\n".join(lines)
        return joined if limit is None else _clip(joined, limit)
    body = strip_editor_notes(body.strip())
    if not body:
        return ""
    text = f"## {title}\n{body}"
    return text if limit is None else _clip(text, limit)


def format_plant_evidence(
    title: str,
    fields: dict[str, str],
    keep: Sequence[str],
    limit: int | None = None,
) -> str:
    """Compact one plant card to named passport fields only."""
    if limit is not None and limit <= 0:
        return ""
    lines = [f"## {title}"]
    latin = fields.get("Латынь")
    if latin and "Латынь" not in keep:
        lines.append(f"Латынь: {latin}")
    ordered = list(keep)
    if not keep:
        for name in fields:
            if name not in ordered and name in _PREFERRED:
                ordered.append(name)
    for name in ordered:
        value = fields.get(name)
        if not value:
            continue
        value = strip_editor_notes(" ".join(value.split()))
        if not value:
            continue
        lines.append(f"{name}: {value}")
        draft = "\n".join(lines)
        if limit is not None and len(draft) >= limit:
            return _clip(draft, limit)
    joined = "\n".join(lines)
    return joined if limit is None else _clip(joined, limit)
