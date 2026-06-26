#!/usr/bin/env bash
# Compile binder kernel from existing source tree (skip download)
set -euo pipefail

SRC="${SRC:-$HOME/wsl-kernel-build/WSL2-Linux-Kernel}"
WIN_OUT="${WIN_OUT:-/mnt/d/wsl-kernel}"
LOG="${LOG:-/mnt/d/EdgeCloudEngine-Lite/tests/device_scale_lab/wsl_kernel_build.log}"

mkdir -p "$(dirname "$LOG")"
exec >>"$LOG" 2>&1
echo "[kernel] $(date -Is) compile-only src=$SRC"

[[ -f "$SRC/Makefile" ]] || { echo "[kernel] FATAL: no source at $SRC"; exit 1; }

cd "$SRC"
CFG=Microsoft/config-wsl
cp -f "$CFG" "${CFG}.bak"

enable_cfg() {
  local key="$1" val="${2:-y}"
  if grep -q "^${key}=" "$CFG" 2>/dev/null; then
    sed -i "s/^${key}=.*/${key}=${val}/" "$CFG"
  elif grep -q "^# ${key} is not set" "$CFG" 2>/dev/null; then
    sed -i "s/^# ${key} is not set.*/${key}=${val}/" "$CFG"
  else
    echo "${key}=${val}" >>"$CFG"
  fi
}

enable_cfg CONFIG_ANDROID y
enable_cfg CONFIG_ANDROID_BINDER_IPC y
enable_cfg CONFIG_ANDROID_BINDERFS y
enable_cfg 'CONFIG_ANDROID_BINDER_DEVICES' '"binder,hwbinder,vndbinder"'

echo "[kernel] binder config:"
grep -E 'CONFIG_ANDROID' "$CFG" | head -10

NPROC=$(nproc)
echo "[kernel] compile (-j${NPROC}) ..."
make -j"${NPROC}" KCONFIG_CONFIG="$CFG"
make INSTALL_MOD_PATH="$PWD/modules" INSTALL_MOD_STRIP=1 KCONFIG_CONFIG="$CFG" modules_install

RELEASE=$(make -s KCONFIG_CONFIG="$CFG" kernelrelease)
echo "[kernel] kernelrelease=$RELEASE"

SUDO_USER="${SUDO_USER:-$USER}" sudo -E bash ./Microsoft/scripts/gen_modules_vhdx.sh \
  "$PWD/modules" "$RELEASE" modules.vhdx

mkdir -p "$WIN_OUT"
cp -f arch/x86/boot/bzImage "$WIN_OUT/bzImage"
cp -f modules.vhdx "$WIN_OUT/modules.vhdx"
echo "$RELEASE" >"$WIN_OUT/kernelrelease.txt"

echo "[kernel] artifacts:"
ls -lh "$WIN_OUT/bzImage" "$WIN_OUT/modules.vhdx"
echo "[kernel] $(date -Is) compile done"
