import json

from verify.checks.paths import repo_root
from verify.checks.registry import run_all
from verify.checks.report import report_to_dict


def main() -> int:
    violations = run_all()
    payload = report_to_dict(violations)
    report_path = repo_root() / "verify" / "report.json"
    text = json.dumps(payload, ensure_ascii=False, indent=2) + chr(10)
    report_path.write_text(text, encoding="utf-8")
    if violations:
        print(f"verify FAILED: {len(violations)} violation(s)")
        for item in violations:
            where = f" ({item.path})" if item.path else ""
            print(f"- {item.rule}{where}: {item.message}")
        return 1
    print("verify OK")
    return 0
