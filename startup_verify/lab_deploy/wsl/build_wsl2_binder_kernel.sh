#!/usr/bin/env bash
# Build WSL2 kernel with Android binder — enables Redroid/Waydroid on Windows via WSL2
# Ref: https://github.com/microsoft/WSL2-Linux-Kernel
#      https://github.com/remote-android/redroid-doc
set -euo pipefail

KERNEL_TAG="${KERNEL_TAG:-linux-msft-wsl-6.6.87.2}"
BUILD_DIR="${BUILD_DIR:-$HOME/wsl-kernel-build}"
WIN_OUT="${WIN_OUT:-/mnt/d/wsl-kernel}"
LOG="${LOG:-/mnt/d/EdgeCloudEngine-Lite/tests/device_scale_lab/wsl_kernel_build.log}"

mkdir -p "$(dirname "$LOG")"
exec > >(tee -a "$LOG") 2>&1

echo "[kernel] $(date -Is) start tag=$KERNEL_TAG build_dir=$BUILD_DIR"

if zcat /proc/config.gz 2>/dev/null | grep -q 'CONFIG_ANDROID_BINDER_IPC=y'; then
  echo "[kernel] binder already enabled in running kernel — skip build"
  exit 0
fi

echo "[kernel] install build deps ..."
sudo DEBIAN_FRONTEND=noninteractive apt-get update -qq
sudo DEBIAN_FRONTEND=noninteractive apt-get install -y \
  build-essential flex bison dwarves libssl-dev libelf-dev cpio qemu-utils \
  git bc python3

mkdir -p "$BUILD_DIR"
cd "$BUILD_DIR"

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SRC_DIR="$BUILD_DIR/WSL2-Linux-Kernel"
bash "$SCRIPT_DIR/fetch_kernel_source.sh"
[[ -f "$SRC_DIR/Makefile" ]] || { echo "[kernel] FATAL: no kernel source"; exit 1; }
[[ -f "$SRC_DIR/Microsoft/scripts/gen_modules_vhdx.sh" ]] || {
  echo "[kernel] FATAL: missing gen_modules_vhdx.sh — wrong source tree?"
  exit 1
}

cd "$SRC_DIR"

CFG=Microsoft/config-wsl
cp -f "$CFG" "${CFG}.bak"

# Enable Android binder (required by Redroid / Waydroid)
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
echo "[kernel] compile (-j${NPROC}, ~15-40 min) ..."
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
echo "[kernel] $(date -Is) build done — run install_wsl2_binder_kernel.ps1 on Windows"
