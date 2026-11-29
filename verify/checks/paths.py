from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def repo_root() -> Path:
    return ROOT
