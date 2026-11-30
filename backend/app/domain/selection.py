from __future__ import annotations

import json
import re

MAX_SELECTED_DOCUMENTS = 6
_SUMMARY_LIMIT = 220
_FENCE_RE = re.compile(r"```(?:json)?\s*(.*?)\s*```", re.DOTALL)


def document_summary(title: str, body: str, limit: int = _SUMMARY_LIMIT) -> str:
    latin = ""
    paragraphs: list[str] = []
    for line in body.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("# ") or stripped.startswith("## "):
            continue
        if stripped.startswith("**Латынь:**"):
            latin = stripped.removeprefix("**Латынь:**").strip()
            continue
        if stripped.startswith("**Группа:**"):
            continue
        paragraphs.append(stripped)
    text = title
    if latin:
        text += f". Латынь: {latin}"
    if paragraphs:
        text += ". " + " ".join(paragraphs)
    if len(text) > limit:
        return text[: limit - 1].rstrip() + "…"
    return text


def build_catalog(documents: list[tuple[str, str, str]]) -> str:
    lines = []
    for path, title, body in documents:
        lines.append(f"- {path}: {document_summary(title, body)}")
    return "\n".join(lines)


def parse_document_ids(raw: str, known: set[str]) -> list[str] | None:
    text = raw.strip()
    if not text:
        return None
    fenced = _FENCE_RE.search(text)
    if fenced:
        text = fenced.group(1).strip()
    start = text.find("[")
    end = text.rfind("]")
    if start == -1 or end == -1 or end < start:
        return None
    try:
        data = json.loads(text[start : end + 1])
    except json.JSONDecodeError:
        return None
    if not isinstance(data, list):
        return None
    selected: list[str] = []
    seen: set[str] = set()
    for item in data:
        if not isinstance(item, str):
            return None
        if item in known and item not in seen:
            selected.append(item)
            seen.add(item)
        if len(selected) >= MAX_SELECTED_DOCUMENTS:
            break
    return selected


def select_documents(
    documents: list[tuple[str, str, str]],
    identifiers: list[str],
) -> list[tuple[str, str]]:
    by_path = {path: (title, body) for path, title, body in documents}
    fragments: list[tuple[str, str]] = []
    for path in identifiers:
        item = by_path.get(path)
        if item is not None:
            fragments.append(item)
    return fragments
