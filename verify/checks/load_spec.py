import yaml

from verify.checks.paths import repo_root


def load_spec() -> dict:
    path = repo_root() / "verify" / "spec.yaml"
    with path.open(encoding="utf-8") as fh:
        data = yaml.safe_load(fh)
    if not isinstance(data, dict):
        raise ValueError("verify/spec.yaml must be a mapping")
    return data
