from __future__ import annotations

from dataclasses import asdict, dataclass


@dataclass(frozen=True)
class Violation:
    rule: str
    message: str
    path: str = ""


def report_to_dict(violations: list[Violation]) -> dict:
    return {
        "ok": not violations,
        "count": len(violations),
        "violations": [asdict(item) for item in violations],
    }
