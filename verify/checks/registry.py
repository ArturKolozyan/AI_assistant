from collections.abc import Callable

from verify.checks.layers import check_layers
from verify.checks.meta import check_required_files
from verify.checks.report import Violation
from verify.checks.secrets import check_forbidden_paths, check_secret_files

Check = Callable[[], list[Violation]]

CHECKS: dict[str, list[Check]] = {
    "META-01": [check_required_files],
    "SECRET-01": [check_forbidden_paths, check_secret_files],
    "C-LAY-01": [check_layers],
}


def run_all() -> list[Violation]:
    violations: list[Violation] = []
    for checks in CHECKS.values():
        for check in checks:
            violations.extend(check())
    return violations
