#!/usr/bin/env bash
# Выкладывает указанный образ на этот сервер.
# Использование: deploy.sh <sha>
# Образ: переменная API_IMAGE или ghcr.io/${GHCR_OWNER}/ai-assistant-api:<sha>
set -euo pipefail

APP_DIR="${APP_DIR:-/opt/ai-assistant}"
COMPOSE_FILE="${APP_DIR}/infra/compose/docker-compose.yml"
ENV_FILE="${APP_DIR}/.env"

if [[ "${1:-}" == "" ]]; then
  echo "Использование: deploy.sh <sha>" >&2
  exit 1
fi

SHA="$1"

if [[ ! -f "${ENV_FILE}" ]]; then
  echo "Нет файла ${ENV_FILE}" >&2
  exit 1
fi

if [[ ! -f "${COMPOSE_FILE}" ]]; then
  echo "Нет файла ${COMPOSE_FILE}. Сначала синхронизируйте репозиторий в ${APP_DIR}." >&2
  exit 1
fi

set -a
# shellcheck disable=SC1090
. "${ENV_FILE}"
set +a

if [[ -z "${DOMAIN:-}" || -z "${POSTGRES_PASSWORD:-}" ]]; then
  echo "В .env должны быть заданы DOMAIN и POSTGRES_PASSWORD." >&2
  exit 1
fi

if [[ -z "${API_IMAGE:-}" ]]; then
  if [[ -z "${GHCR_OWNER:-}" ]]; then
    echo "Задайте API_IMAGE или GHCR_OWNER в окружении." >&2
    exit 1
  fi
  OWNER_LC="$(echo "${GHCR_OWNER}" | tr '[:upper:]' '[:lower:]')"
  API_IMAGE="ghcr.io/${OWNER_LC}/ai-assistant-api:${SHA}"
fi
export API_IMAGE

# Сертификаты НУЦ Минцифры: без них запросы к API Max не проходят проверку TLS.
if [[ -d "${APP_DIR}/infra/certs" ]]; then
  cp "${APP_DIR}"/infra/certs/*.crt /usr/local/share/ca-certificates/
  update-ca-certificates >/dev/null
fi

if [[ -n "${GHCR_TOKEN:-}" && -n "${GHCR_USER:-}" ]]; then
  echo "${GHCR_TOKEN}" | docker login ghcr.io -u "${GHCR_USER}" --password-stdin
fi

docker pull "${API_IMAGE}"
docker compose --env-file "${ENV_FILE}" -f "${COMPOSE_FILE}" --project-directory "${APP_DIR}" up -d --remove-orphans --wait
docker image prune -f >/dev/null

echo "Выложен ${API_IMAGE}"
