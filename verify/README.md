# verify/

Контракт устройства кода. Все правила из `spec.yaml` активны сразу. `run.sh` ничего не ставит и не поднимает базу.

## Локально

Python 3.12, затем:

```bash
python -m pip install -r backend/requirements-verify.txt -r verify/requirements.txt
```

На PATH нужны actionlint и shellcheck тех же версий, что в workflow **Verify**. Запуск:

```bash
bash verify/run.sh
```

Отчёт: `verify/report.json` (gitignore).

## Как устроен контракт

- `spec.yaml` — закон: слои, обязательные файлы, правила по id.
- `checks/` — проверки; `python -m verify.checks` пишет `report.json`.
- `test-fixtures/<RULE>.yaml` — самопроверка: чистый случай даёт 0 нарушений, каждый грязный случай — больше 0. Запуск: `python -m verify.checks.selftest`.
- Инструменты запускаются по-настоящему: ruff, mypy, import-linter.

Вход для агента и карта репозитория — [AGENTS.md](../AGENTS.md).
