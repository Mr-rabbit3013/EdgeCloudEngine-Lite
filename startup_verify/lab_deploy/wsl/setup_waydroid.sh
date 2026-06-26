#!/usr/bin/env bash
# Waydroid - schemes S6/S8; stock WSL2 often lacks binder/systemd
set -euo pipefail

echo "[lab] Waydroid install (Ubuntu WSL2 experimental)"

if ! grep -qi microsoft /proc/version 2>/dev/null; then
  echo "[lab] native Linux - Waydroid supported"
fi

sudo apt-get update -qq
sudo DEBIAN_FRONTEND=noninteractive apt-get install -y curl ca-certificates python3

if ! command -v waydroid >/dev/null 2>&1; then
  echo "[lab] add Waydroid apt repo ..."
  curl -fsSL https://repo.waydro.id | sudo bash
  sudo apt-get install -y waydroid
fi

echo "[lab] waydroid init (large download) ..."
if ! sudo waydroid init -s GAPPS -f; then
  echo "[lab] ERROR: waydroid init failed (binder/ashmem/systemd on WSL2)"
  exit 1
fi

sudo systemctl enable --now waydroid-container 2>/dev/null || {
  echo "[lab] WARN: systemd unavailable, try waydroid container start"
  sudo waydroid container start || true
}

sudo waydroid session start &
sleep 15
waydroid status || true
waydroid shell getprop ro.build.version.release 2>/dev/null || true
echo "[lab] Waydroid setup finished"
