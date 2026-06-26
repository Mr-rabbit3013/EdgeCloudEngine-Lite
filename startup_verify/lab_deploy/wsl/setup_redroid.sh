#!/usr/bin/env bash
# Redroid in Ubuntu WSL2 - schemes S5/S7
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "$0")/../../../.." && pwd)"
COMPOSE_FILE="$REPO_ROOT/startup_verify/lab_deploy/docker-compose.redroid.yml"

echo "[lab] Ubuntu $(lsb_release -ds 2>/dev/null || uname -a)"
echo "[lab] compose=$COMPOSE_FILE"

if ! command -v docker >/dev/null 2>&1; then
  echo "[lab] install docker.io ..."
  sudo apt-get update -qq
  sudo DEBIAN_FRONTEND=noninteractive apt-get install -y docker.io curl adb
  sudo usermod -aG docker "$USER" || true
fi

if lsmod 2>/dev/null | grep -q binder; then
  echo "[lab] binder module loaded"
else
  echo "[lab] WARN: no binder module - stock WSL2 may not run Redroid"
fi

docker compose -f "$COMPOSE_FILE" pull
docker compose -f "$COMPOSE_FILE" up -d

echo "[lab] wait for Redroid ..."
sleep 20
docker compose -f "$COMPOSE_FILE" ps

adb connect 127.0.0.1:5555 || true
adb devices -l || true
echo "[lab] Redroid done: lab_redroid @ 127.0.0.1:5555"
