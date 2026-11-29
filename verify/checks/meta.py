from pathlib import Path

from verify.checks.load_spec import load_spec
from verify.checks.paths import repo_root
from verify.checks.report import Violation


def check_required_files(root: Path | None = None) -> list[Violation]:
    base = root or repo_root()
    spec = load_spec()
    violations: list[Violation] = []
    for rel in spec.get("repo_files", []):
        if not (base / rel).is_file():
            violations.append(
                Violation(rule="META-01", message=f"Отсутствует обязательный файл: {rel}", path=rel)
            )
    return violations
