from __future__ import annotations

import re
from collections.abc import Sequence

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


def compact_evidence(title: str, body: str, limit: int) -> str:
    """Build a bounded evidence block for the model from a KB document."""
    if limit <= 0:
        return ""
    fields = extract_passport_fields(body)
    lines = [f"## {title}"]
    if fields:
        preferred_rank = {name: index for index, name in enumerate(_PREFERRED)}
        fields.sort(key=lambda item: preferred_rank.get(item[0], 1000))
        for name, value in fields:
            value = " ".join(value.split())
            if len(value) > 400:
                value = value[:400].rstrip() + "…"
            lines.append(f"{name}: {value}")
            draft = "\n".join(lines)
            if len(draft) >= limit:
                return _clip(draft, limit)
        return _clip("\n".join(lines), limit)
    return _clip(f"## {title}\n{body.strip()}", limit)


def format_plant_evidence(
    title: str,
    fields: dict[str, str],
    keep: Sequence[str],
    limit: int,
) -> str:
    """Compact one plant card to named passport fields only."""
    if limit <= 0:
        return ""
    lines = [f"## {title}"]
    latin = fields.get("Латынь")
    if latin and "Латынь" not in keep:
        lines.append(f"Латынь: {latin}")
    ordered = list(keep)
    for name in fields:
        if name not in ordered and name in _PREFERRED:
            ordered.append(name)
    for name in ordered:
        value = fields.get(name)
        if not value:
            continue
        value = " ".join(value.split())
        if len(value) > 280:
            value = value[:280].rstrip() + "…"
        lines.append(f"{name}: {value}")
        draft = "\n".join(lines)
        if len(draft) >= limit:
            return _clip(draft, limit)
    return _clip("\n".join(lines), limit)
