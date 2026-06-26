# -*- coding: utf-8 -*-
from __future__ import annotations

import json
import subprocess
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Optional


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


def prune_offline_tcp_entries() -> None:
    """Disconnect stale TCP adb entries stuck in offline state."""
    proc = subprocess.run(
        ["adb", "devices"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=30,
        check=False,
    )
    for line in (proc.stdout or "").splitlines()[1:]:
        line = line.strip()
        if not line or "\t" not in line:
            continue
        serial, state = line.split("\t", 1)
        serial = serial.strip()
        if state.strip() == "offline" and (":" in serial):
            subprocess.run(
                ["adb", "disconnect", serial],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=15,
                check=False,
            )


def discover_online_devices(*, prune_offline: bool = True) -> List[str]:
    """All adb serials currently in ``device`` state (no fixed port assumption)."""
    if prune_offline:
        prune_offline_tcp_entries()
    return adb_devices()


def resolve_benchmark_devices(
    configured: List[str],
    *,
    use_adb_online_only: bool,
) -> List[str]:
    online = discover_online_devices()
    if use_adb_online_only:
        return online
    return filter_configured_devices(configured, online)


def make_temp_verify_config(
    template_path: Path,
    device_ids: List[str],
    *,
    short_timeouts: bool = False,
) -> Path:
    """Build verify_config JSON for exactly the online device_ids (dynamic ports)."""
    raw = json.loads(template_path.read_text(encoding="utf-8"))
    templates = {
        str(item.get("device_id")): item
        for item in (raw.get("devices") or [])
        if isinstance(item, dict) and item.get("device_id")
    }
    devices: List[Dict[str, Any]] = []
    for idx, device_id in enumerate(device_ids):
        base = dict(templates.get(device_id) or {})
        base.setdefault("device_id", device_id)
        base.setdefault("label", f"device-{idx}")
        base.setdefault("system_port", 8200 + idx)
        base.setdefault("appium_port", 4723)
        devices.append(base)
    raw["devices"] = devices
    rpa = dict(raw.get("rpa") or {})
    rpa["max_workers"] = max(1, len(devices))
    if short_timeouts:
        rpa["mode_screen_timeout_sec"] = min(float(rpa.get("mode_screen_timeout_sec", 120)), 45)
        rpa["mode_sync_timeout_sec"] = min(float(rpa.get("mode_sync_timeout_sec", 180)), 90)
        rpa["app_launch_wait_sec"] = min(float(rpa.get("app_launch_wait_sec", 15)), 10)
        rpa["search_result_wait_sec"] = min(float(rpa.get("search_result_wait_sec", 4)), 4)
    raw["rpa"] = rpa
    tmp = Path(tempfile.mkstemp(suffix="_scale_verify.json")[1])
    tmp.write_text(json.dumps(raw, ensure_ascii=False, indent=2), encoding="utf-8")
    return tmp
