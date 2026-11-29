from __future__ import annotations

from pathlib import Path


def knowledge_base_path() -> Path:
    docker = Path("/app/kb")
    if docker.is_dir():
        return docker
    for parent in Path(__file__).resolve().parents:
        candidate = parent / "kb"
        if candidate.is_dir():
            return candidate
    return docker


def _title(path: Path, text: str) -> str:
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith("# "):
            return stripped[2:].strip()
    return path.stem


def load_documents(root: Path) -> list[tuple[str, str, str]]:
    if not root.is_dir():
        return []
    documents: list[tuple[str, str, str]] = []
    for path in sorted(root.rglob("*.md")):
        if path.name.lower() == "readme.md":
            continue
        text = path.read_text(encoding="utf-8")
        documents.append((str(path.relative_to(root)), _title(path, text), text))
    return documents
