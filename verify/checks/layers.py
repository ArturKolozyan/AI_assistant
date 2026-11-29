import shutil
import subprocess
from pathlib import Path

from verify.checks.paths import repo_root
from verify.checks.report import Violation


def check_layers(root: Path | None = None) -> list[Violation]:
    base = root or repo_root()
    binary = shutil.which("lint-imports")
    if not binary:
        return [
            Violation(
                rule="C-LAY-01",
                message="На PATH нет команды lint-imports",
                path="backend/.importlinter",
            )
        ]
    result = subprocess.run(
        [binary, str(base / "backend" / ".importlinter")],
        cwd=base / "backend",
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode == 0:
        return []
    output = (result.stdout or "") + (result.stderr or "")
    return [
        Violation(
            rule="C-LAY-01",
            message=output.strip() or "import-linter завершился с ошибкой",
            path="backend/.importlinter",
        )
    ]
