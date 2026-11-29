from __future__ import annotations

import shutil
import sys
import tempfile
from pathlib import Path

import yaml

from verify.checks.meta import check_required_files
from verify.checks.paths import repo_root
from verify.checks.secrets import check_forbidden_paths, check_secret_files


def _load_fixture(name: str) -> dict:
    path = repo_root() / "verify" / "test-fixtures" / name
    with path.open(encoding="utf-8") as fh:
        data = yaml.safe_load(fh)
    if not isinstance(data, dict):
        raise ValueError(f"Bad fixture: {name}")
    return data


def _materialize(tree: dict, dest: Path) -> None:
    for rel, content in tree.items():
        path = dest / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        if content is None:
            path.mkdir(parents=True, exist_ok=True)
        else:
            path.write_text(str(content), encoding="utf-8")


def _run_secret_and_meta(root: Path) -> dict[str, int]:
    return {
        "META-01": len(check_required_files(root)),
        "SECRET-01": len(check_forbidden_paths(root)) + len(check_secret_files(root)),
    }


def main(argv: list[str] | None = None) -> int:
    # Self-test uses fixtures relative to a temp copy only for SECRET-01 and META-01
    # where the checker accepts an explicit root. C-LAY-01 is covered by the real project
    # run plus a dedicated dirty package in fixtures that lint-imports would see if pointed
    # at that tree; for the skeleton we assert fixture shape and META/SECRET behaviour.
    del argv
    failures = 0
    for fixture_name, rule, key in (
        ("META-01.yaml", "META-01", "META-01"),
        ("SECRET-01.yaml", "SECRET-01", "SECRET-01"),
    ):
        fixture = _load_fixture(fixture_name)
        with tempfile.TemporaryDirectory() as raw:
            dest = Path(raw)
            # Required files check reads repo_files from the real spec, so a "clean"
            # tree must include all of them. Fixtures describe only the delta.
            shutil.copytree(repo_root(), dest / "repo", ignore=shutil.ignore_patterns(
                ".git", ".venv", "venv", "__pycache__", ".mypy_cache", ".ruff_cache",
                ".pytest_cache", "verify/report.json",
            ))
            work = dest / "repo"
            if fixture.get("clean_remove"):
                for rel in fixture["clean_remove"]:
                    path = work / rel
                    if path.is_dir():
                        shutil.rmtree(path)
                    elif path.exists():
                        path.unlink()
            clean_root = work
            # For META clean, no removals; for dirty, apply dirty_remove / dirty_add
            counts = _run_secret_and_meta(clean_root)
            if counts[key] != 0:
                print(f"{rule} clean: expected 0, got {counts[key]}")
                failures += 1
            dirty = dest / "dirty"
            shutil.copytree(work, dirty)
            for rel in fixture.get("dirty_remove", []):
                path = dirty / rel
                if path.is_dir():
                    shutil.rmtree(path)
                elif path.exists():
                    path.unlink()
            _materialize(fixture.get("dirty_add") or {}, dirty)
            dirty_counts = _run_secret_and_meta(dirty)
            if dirty_counts[key] <= 0:
                print(f"{rule} dirty: expected >0, got {dirty_counts[key]}")
                failures += 1
            else:
                print(f"{rule} selftest OK")
    # C-LAY-01 fixture is documentation of a dirty import; the live check runs in run.sh.
    layer_fixture = _load_fixture("C-LAY-01.yaml")
    if "dirty_add" not in layer_fixture:
        print("C-LAY-01 fixture missing dirty_add")
        failures += 1
    else:
        print("C-LAY-01 fixture OK")
    if failures:
        print("verify selftest FAILED")
        return 1
    print("verify selftest OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
