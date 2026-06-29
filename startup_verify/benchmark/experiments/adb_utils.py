# -*- coding: utf-8 -*-
from __future__ import annotations

import json
import subprocess
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Optional


def adb_devices() -> List[str]:
    return [entry["serial"] for entry in adb_device_entries()]


def adb_device_entries() -> List[Dict[str, str]]:
    """Parse ``adb devices -l``; each entry has serial + optional product/model/device attrs."""
    proc = subprocess.run(
        ["adb", "devices", "-l"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=30,
        check=False,
    )
    entries: List[Dict[str, str]] = []
    for line in (proc.stdout or "").splitlines()[1:]:
        line = line.strip()
        if not line:
            continue
        if "\t" in line:
            head, state_part = line.split("\t", 1)
            tokens = head.split() + state_part.split()
        else:
            tokens = line.split()
        if len(tokens) < 2 or tokens[1] != "device":
            continue
        serial = tokens[0].strip()
        attrs: Dict[str, str] = {"serial": serial}
        for token in tokens[2:]:
            if ":" in token:
                key, val = token.split(":", 1)
                attrs[key.strip()] = val.strip()
        entries.append(attrs)
    return entries


def _device_fingerprint(entry: Dict[str, str]) -> tuple[str, str, str]:
    return (
        str(entry.get("product") or ""),
        str(entry.get("model") or ""),
        str(entry.get("device") or ""),
    )


def _is_mumu_tcp_serial(serial: str) -> bool:
    return serial.startswith("127.0.0.1:") or serial.startswith("localhost:")


def _is_emulator_serial(serial: str) -> bool:
    return serial.startswith("emulator-")


def dedupe_mirror_adb_devices(entries: List[Dict[str, str]]) -> List[str]:
    """MuMu 等会把同一实例同时注册为 ``127.0.0.1:port`` 与 ``emulator-5554``，去重后只保留 TCP 口。"""
    grouped: Dict[tuple[str, str, str], List[Dict[str, str]]] = {}
    for entry in entries:
        fp = _device_fingerprint(entry)
        if not any(fp):
            grouped.setdefault(("__unique__", entry["serial"], ""), []).append(entry)
            continue
        grouped.setdefault(fp, []).append(entry)

    chosen: List[str] = []
    for fp, group in grouped.items():
        if len(group) == 1:
            chosen.append(group[0]["serial"])
            continue
        tcp = [e for e in group if _is_mumu_tcp_serial(e["serial"])]
        emu = [e for e in group if _is_emulator_serial(e["serial"])]
        if tcp and emu:
            chosen.extend(e["serial"] for e in tcp)
            continue
        # 同指纹多开且无 TCP/emulator 成对：保留全部（真多实例）
        chosen.extend(e["serial"] for e in group)
    return sorted(set(chosen), key=lambda s: (0 if _is_mumu_tcp_serial(s) else 1, s))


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
    """All adb serials in ``device`` state; MuMu mirror ``emulator-*`` duplicates removed."""
    if prune_offline:
        prune_offline_tcp_entries()
    entries = adb_device_entries()
    return dedupe_mirror_adb_devices(entries)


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
