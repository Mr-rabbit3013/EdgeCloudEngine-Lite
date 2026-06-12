from __future__ import annotations

import json
import logging
import os
import subprocess
from dataclasses import asdict
from pathlib import Path
from typing import Any, Dict, List, Optional

from startup_verify.rpa.concurrency import run_devices_for_cycle
from startup_verify.rpa.device_runner import build_device_verify_jobs
from startup_verify.server.mode_assignment import assign_game_modes, summarize_mode_assignment
from startup_verify.verify_config import VerifyConfig, load_verify_config, require_devices

logger = logging.getLogger(__name__)


def connect_adb_devices(device_ids: List[str]) -> List[Dict[str, str]]:
    results: List[Dict[str, str]] = []
    for device_id in device_ids:
        proc = subprocess.run(
            ["adb", "connect", device_id],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        output = (proc.stdout or proc.stderr or "").strip()
        ok = proc.returncode == 0 and ("connected" in output.lower() or "already" in output.lower())
        results.append({"device_id": device_id, "ok": str(ok), "message": output})
        logger.info("[server] adb connect %s -> %s", device_id, output)
    return results


def _resolve_mode_seed() -> int | None:
    raw = os.environ.get("STARTUP_VERIFY_MODE_SEED", "").strip()
    if not raw:
        return None
    return int(raw)


def build_verify_plan(cfg: VerifyConfig, *, execute: bool, config_path: Path) -> Dict[str, Any]:
    devices = require_devices(cfg)
    mode_assignments = assign_game_modes(
        [d.device_id for d in devices],
        cfg.app.game_modes,
        seed=_resolve_mode_seed(),
    )
    sync_dir = None
    if execute:
        from startup_verify.rpa.device_runner import make_shared_mode_sync_dir

        sync_dir = make_shared_mode_sync_dir(cfg)
    jobs = build_device_verify_jobs(
        cfg,
        execute=execute,
        config_path=config_path,
        mode_assignments=mode_assignments,
        sync_dir=sync_dir,
    )
    return {
        "execute": execute,
        "device_count": len(devices),
        "search_keyword": cfg.app.search_keyword,
        "game_match_text": cfg.app.game_match_text,
        "game_modes": cfg.app.game_modes,
        "mode_assignments": mode_assignments,
        "mode_summary": summarize_mode_assignment(mode_assignments),
        "mode_sync_dir": str(sync_dir) if sync_dir else "",
        "app_package": cfg.app.package,
        "jobs": [asdict(job) for job in jobs],
    }


def run_verify_cycle(
    cfg: VerifyConfig,
    *,
    execute: bool,
    config_path: Path,
    connect_adb: bool = True,
) -> Dict[str, Any]:
    devices = require_devices(cfg)
    device_ids = [d.device_id for d in devices]

    adb_results: List[Dict[str, str]] = []
    if connect_adb:
        adb_results = connect_adb_devices(device_ids)

    plan = build_verify_plan(cfg, execute=execute, config_path=config_path)
    jobs = build_device_verify_jobs(
        cfg,
        execute=execute,
        config_path=config_path,
        mode_assignments=plan["mode_assignments"],
        sync_dir=Path(plan["mode_sync_dir"]) if plan.get("mode_sync_dir") else None,
    )
    logger.info("[server] mode assignments: %s", plan["mode_summary"])

    if not execute:
        return {
            "ok": True,
            "dry_run": True,
            "plan": plan,
            "adb": adb_results,
            "reports": [],
        }

    reports = run_devices_for_cycle(cfg, jobs)
    ok = all(item.get("ok") for item in reports)
    summary = {
        "ok": ok,
        "dry_run": False,
        "plan": plan,
        "adb": adb_results,
        "reports": reports,
    }
    logger.info(
        "[server] verify cycle finished ok=%s success=%d/%d",
        ok,
        sum(1 for r in reports if r.get("ok")),
        len(reports),
    )
    return summary


def dump_plan_json(plan: Dict[str, Any], out_path: Optional[Path] = None) -> str:
    text = json.dumps(plan, ensure_ascii=False, indent=2)
    if out_path:
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(text, encoding="utf-8")
    return text
