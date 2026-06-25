# -*- coding: utf-8 -*-
"""容器内探测：ADB 是否可达宿主机 adb server。"""
from __future__ import annotations

import os
import subprocess
import sys


def main() -> int:
    host = os.environ.get("ADB_SERVER_HOST", "host.docker.internal")
    port = os.environ.get("ADB_SERVER_PORT", "5037")
    print(f"probe adb server {host}:{port}")
    proc = subprocess.run(
        ["adb", "-H", host, "-P", str(port), "devices"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=30,
        check=False,
    )
    print(proc.stdout or "")
    print(proc.stderr or "", file=sys.stderr)
    return 0 if proc.returncode == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
