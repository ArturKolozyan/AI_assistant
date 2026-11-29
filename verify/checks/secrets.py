from pathlib import Path

from verify.checks.load_spec import load_spec
from verify.checks.paths import repo_root
from verify.checks.report import Violation

_SECRET_NAMES = {".env", "id_rsa", "id_dsa", "id_ed25519"}
_SECRET_SUFFIXES = {".pem", ".key", ".p12", ".pfx"}


def check_forbidden_paths(root: Path | None = None) -> list[Violation]:
    base = root or repo_root()
    spec = load_spec()
    violations: list[Violation] = []
    for rel in spec.get("forbidden_paths", []):
        path = base / rel
        if path.exists():
            violations.append(
                Violation(
                    rule="SECRET-01",
                    message=f"Запрещённый путь не должен быть в репозитории: {rel}",
                    path=rel,
                )
            )
    return violations


def check_secret_files(root: Path | None = None) -> list[Violation]:
    base = root or repo_root()
    violations: list[Violation] = []
    skip_parts = {".git", ".venv", "venv", "__pycache__", ".mypy_cache", ".ruff_cache", ".pytest_cache"}
    for path in base.rglob("*"):
        if not path.is_file():
            continue
        if any(part in skip_parts for part in path.parts):
            continue
        name = path.name
        if name == ".env.example":
            continue
        if name in _SECRET_NAMES or path.suffix in _SECRET_SUFFIXES:
            rel = path.relative_to(base).as_posix()
            violations.append(
                Violation(rule="SECRET-01", message=f"Похожий на секрет файл: {rel}", path=rel)
            )
    return violations
