# -*- coding: utf-8 -*-
from __future__ import annotations

import subprocess
from typing import Any, Dict, List


def adb_devices() -> List[str]:
    proc = subprocess.run(
        ["adb", "devices"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=30,
        check=False,
    )
    ids: List[str] = []
    for line in (proc.stdout or "").splitlines()[1:]:
        line = line.strip()
        if not line or "\t" not in line:
            continue
        serial, state = line.split("\t", 1)
        if state.strip() == "device":
            ids.append(serial.strip())
    return ids


def adb_connect(device_id: str) -> Dict[str, Any]:
    proc = subprocess.run(
        ["adb", "connect", device_id],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=30,
        check=False,
    )
    output = (proc.stdout or proc.stderr or "").strip()
    ok = proc.returncode == 0 and ("connected" in output.lower() or "already" in output.lower())
    return {"device_id": device_id, "ok": ok, "message": output}


def filter_configured_devices(configured: List[str], online: List[str]) -> List[str]:
    online_set = set(online)
    matched = [d for d in configured if d in online_set]
    return matched
