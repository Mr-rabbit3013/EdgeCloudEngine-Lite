#!/usr/bin/env bash
# Download official Microsoft WSL2 kernel source matching KERNEL_TAG
set -euo pipefail

KERNEL_TAG="${KERNEL_TAG:-linux-msft-wsl-6.6.87.2}"
BUILD_DIR="${BUILD_DIR:-$HOME/wsl-kernel-build}"
WIN_ARCHIVE="${WIN_ARCHIVE:-/mnt/d/wsl-kernel/wsl-kernel-src.tar.gz}"
LOG="${LOG:-/mnt/d/EdgeCloudEngine-Lite/tests/device_scale_lab/wsl_kernel_build.log}"

mkdir -p "$(dirname "$LOG")"
exec >>"$LOG" 2>&1
echo "[fetch] $(date -Is) tag=$KERNEL_TAG"

SRC_DIR="$BUILD_DIR/WSL2-Linux-Kernel"
ARCHIVE="$BUILD_DIR/wsl-kernel-src.tar.gz"
SRC_URL="https://github.com/microsoft/WSL2-Linux-Kernel/archive/refs/tags/${KERNEL_TAG}.tar.gz"

mkdir -p "$BUILD_DIR"

if [[ -f "$SRC_DIR/Makefile" ]]; then
  ver=$(make -C "$SRC_DIR" -s kernelrelease 2>/dev/null || true)
  if [[ "$ver" == *6.6.87* ]] && [[ -f "$SRC_DIR/Microsoft/scripts/gen_modules_vhdx.sh" ]]; then
    echo "[fetch] existing source OK: kernelrelease=$ver"
    exit 0
  fi
  echo "[fetch] removing stale source (kernelrelease=$ver)"
  rm -rf "$SRC_DIR"
fi

if [[ -f "$WIN_ARCHIVE" ]]; then
  sz=$(stat -c%s "$WIN_ARCHIVE" 2>/dev/null || echo 0)
  if [[ "$sz" -gt 50000000 ]]; then
    echo "[fetch] use $WIN_ARCHIVE ($sz bytes)"
    cp -f "$WIN_ARCHIVE" "$ARCHIVE"
  fi
fi

if [[ ! -f "$ARCHIVE" ]]; then
  mirrors=(
    "https://kkgithub.com/microsoft/WSL2-Linux-Kernel/archive/refs/tags/${KERNEL_TAG}.tar.gz"
    "https://ghfast.top/${SRC_URL}"
    "https://mirror.ghproxy.com/${SRC_URL}"
    "$SRC_URL"
  )
  for mirror in "${mirrors[@]}"; do
    echo "[fetch] try $mirror"
    rm -f "$ARCHIVE"
    if curl -fL --connect-timeout 30 --max-time 7200 -C - -o "$ARCHIVE" "$mirror"; then
      sz=$(stat -c%s "$ARCHIVE" 2>/dev/null || echo 0)
      echo "[fetch] downloaded $sz bytes"
      if [[ "$sz" -gt 50000000 ]]; then
        cp -f "$ARCHIVE" "$WIN_ARCHIVE" 2>/dev/null || true
        break
      fi
    fi
    rm -f "$ARCHIVE"
  done
fi

if [[ ! -f "$ARCHIVE" ]]; then
  echo "[fetch] tarball failed, try git ..."
  for repo in \
    "https://kkgithub.com/microsoft/WSL2-Linux-Kernel.git" \
    "https://github.com/microsoft/WSL2-Linux-Kernel.git"; do
    echo "[fetch] git clone $repo ($KERNEL_TAG)"
    rm -rf "$SRC_DIR"
    if git clone --depth 1 --branch "$KERNEL_TAG" "$repo" "$SRC_DIR"; then
      if [[ -f "$SRC_DIR/Microsoft/scripts/gen_modules_vhdx.sh" ]]; then
        echo "[fetch] git clone OK"
        exit 0
      fi
    fi
  done
  echo "[fetch] FATAL: cannot obtain kernel source"
  exit 1
fi

sz=$(stat -c%s "$ARCHIVE")
if [[ "$sz" -lt 50000000 ]]; then
  echo "[fetch] FATAL: archive too small ($sz bytes)"
  exit 1
fi

echo "[fetch] extract ..."
tar -xzf "$ARCHIVE" -C "$BUILD_DIR"
EXTRACTED="$BUILD_DIR/WSL2-Linux-Kernel-${KERNEL_TAG}"
if [[ ! -d "$EXTRACTED" ]]; then
  EXTRACTED=$(find "$BUILD_DIR" -maxdepth 1 -type d -name 'WSL2-Linux-Kernel-*' | head -1)
fi
[[ -n "$EXTRACTED" && -d "$EXTRACTED" ]] || { echo "[fetch] FATAL: bad archive layout"; exit 1; }
mv "$EXTRACTED" "$SRC_DIR"
rm -f "$ARCHIVE"

[[ -f "$SRC_DIR/Microsoft/scripts/gen_modules_vhdx.sh" ]] || {
  echo "[fetch] FATAL: missing gen_modules_vhdx.sh"
  exit 1
}
echo "[fetch] OK: $(make -C "$SRC_DIR" -s kernelrelease 2>/dev/null || echo unknown)"
