# -*- coding: utf-8 -*-
from __future__ import annotations

import logging
from typing import Any, Dict, List

from startup_verify.benchmark.config import BenchmarkConfig
from startup_verify.benchmark.experiments.adb_utils import (
    adb_connect,
    adb_devices,
    discover_online_devices,
    filter_configured_devices,
    make_temp_verify_config,
    resolve_benchmark_devices,
)
from startup_verify.benchmark.metrics import Timer, host_snapshot, measure_host_resources, merge_resource_payload
from startup_verify.runner import run_logic_only
from startup_verify.verify_config import load_verify_config, require_devices

logger = logging.getLogger(__name__)


def run_e0_baseline(cfg: BenchmarkConfig) -> List[Dict[str, Any]]:
    results: List[Dict[str, Any]] = []
    verify_cfg = load_verify_config(str(cfg.verify_config_path))
    configured = [d.device_id for d in require_devices(verify_cfg)]

    if cfg.experiments.e0_adb_connect and cfg.adb_connect_on_start:
        online_for_connect = discover_online_devices()
        targets = online_for_connect if cfg.experiments.e1_use_adb_online_devices else configured
        with measure_host_resources() as host:
            for device_id in targets:
                timer = Timer()
                conn = adb_connect(device_id)
                conn["elapsed_ms"] = round(timer.elapsed_ms(), 2)
                results.append({"id": "E0-1", "name": "adb_connect", **conn})
        results.append({"id": "E0-1-host", "name": "adb_connect_host_resources", **host.as_dict()})

    online = discover_online_devices()
    matched = resolve_benchmark_devices(
        configured,
        use_adb_online_only=cfg.experiments.e1_use_adb_online_devices,
    )
    results.append(
        {
            "id": "E0-1b",
            "name": "adb_devices_snapshot",
            "configured_devices": configured,
            "online_devices": online,
            "matched_devices": matched,
            "matched_count": len(matched),
            "configured_count": len(configured),
            "device_discovery": "adb_online_only" if cfg.experiments.e1_use_adb_online_devices else "verify_config_intersection",
        }
    )

    repeat = max(1, cfg.experiments.e0_dry_run_repeat)
    dry_samples: List[float] = []
    last_plan: Dict[str, Any] = {}
    for i in range(repeat):
        timer = Timer()
        payload = run_logic_only(cfg.verify_config_path)
        elapsed = timer.elapsed_ms()
        dry_samples.append(elapsed)
        last_plan = payload.get("plan") or {}
        logger.info("[E0-2] dry-run #%d elapsed_ms=%.1f", i + 1, elapsed)

    from startup_verify.benchmark.metrics import latency_summary_ms

    results.append(
        {
            "id": "E0-2",
            "name": "startup_verify_dry_run",
            "repeat": repeat,
            "latency_ms": latency_summary_ms(dry_samples),
            "plan_device_count": last_plan.get("device_count"),
            "mode_summary": last_plan.get("mode_summary"),
        }
    )

    timer = Timer()
    host = host_snapshot()
    host["collect_ms"] = round(timer.elapsed_ms(), 2)
    results.append({"id": "E0-3", "name": "host_snapshot_end", "host": host})
    return results
