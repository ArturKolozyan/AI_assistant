#!/usr/bin/env bash
# Единственный вход качества. Зависимости готовит CI или локальный setup — сюда пакеты не ставим.
set -uo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT" || exit 1
export PYTHONPATH="$ROOT${PYTHONPATH:+:$PYTHONPATH}"

STATUS=0
step() {
  local name="$1"
  shift
  echo ""
  echo ">>> $name"
  if "$@"; then
    echo "<<< $name OK"
  else
    local rc=$?
    echo "<<< $name FAIL rc=$rc"
    STATUS=1
  fi
}

require_cmd() {
  local name="$1"
  if ! hash "$name" 2>/dev/null; then
    echo "FATAL: required command not on PATH: $name" >&2
    exit 1
  fi
}

require_cmd python
require_cmd ruff
require_cmd mypy
require_cmd lint-imports
require_cmd actionlint
require_cmd shellcheck

step "actionlint" actionlint
step "shellcheck" bash -c "set -euo pipefail; shellcheck -x verify/run.sh infra/deploy/*.sh"
step "verify-selftest" python -m verify.checks.selftest
step "ruff" ruff check --config backend/ruff.toml backend
step "mypy" bash -c "cd backend && mypy --config-file mypy.ini app"
step "import-linter" bash -c "cd backend && lint-imports .importlinter"
step "verify-checks" python -m verify.checks
step "backend-pytest" env PYTHONPATH="$ROOT/backend" python -m pytest --rootdir="$ROOT/backend" "$ROOT/backend/tests"

echo ""
if [[ "$STATUS" -eq 0 ]]; then
  echo "verify/run.sh OK"
else
  echo "verify/run.sh FAILED (see verify/report.json and step logs)"
fi
exit "$STATUS"
