#!/usr/bin/env bash
# Готовит чистый Ubuntu-сервер к выкладке бота. Запускать на машине от root.
set -euo pipefail

APP_DIR="${APP_DIR:-/opt/ai-assistant}"

if [[ "$(id -u)" -ne 0 ]]; then
  echo "Запустите скрипт от root." >&2
  exit 1
fi

export DEBIAN_FRONTEND=noninteractive
apt-get update
apt-get install -y --no-install-recommends ca-certificates curl gnupg ufw

if ! command -v docker >/dev/null 2>&1; then
  install -m 0755 -d /etc/apt/keyrings
  curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
  chmod a+r /etc/apt/keyrings/docker.asc
  # shellcheck disable=SC1091
  . /etc/os-release
  echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/ubuntu ${VERSION_CODENAME} stable" > /etc/apt/sources.list.d/docker.list
  apt-get update
  apt-get install -y --no-install-recommends docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
fi

systemctl enable --now docker

ufw default deny incoming
ufw default allow outgoing
ufw allow 22/tcp
ufw allow 80/tcp
ufw allow 443/tcp
ufw --force enable

mkdir -p "${APP_DIR}/infra"
chmod 0750 "${APP_DIR}"

echo "Сервер подготовлен. Положите .env в ${APP_DIR}/.env и выкладывайте infra/deploy/deploy.sh"
