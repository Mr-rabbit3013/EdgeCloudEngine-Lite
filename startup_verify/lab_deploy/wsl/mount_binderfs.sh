#!/usr/bin/env bash
# Mount binderfs after custom WSL2 kernel boot (if /dev/binder missing)
set -euo pipefail

if [[ -e /dev/binder ]]; then
  echo "[binder] /dev/binder exists"
  exit 0
fi

sudo mkdir -p /dev/binderfs
if ! mountpoint -q /dev/binderfs 2>/dev/null; then
  sudo mount -t binder binder /dev/binderfs
fi
for n in binder hwbinder vndbinder; do
  if [[ ! -e /dev/$n ]]; then
    sudo ln -sf "binderfs/$n" "/dev/$n" 2>/dev/null || \
      sudo ln -sf "/dev/binderfs/$n" "/dev/$n"
  fi
done
ls -la /dev/binder* 2>/dev/null || true
echo "[binder] binderfs ready"
