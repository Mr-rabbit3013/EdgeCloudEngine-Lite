# -*- coding: utf-8 -*-
from __future__ import annotations

import logging
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

from startup_verify.benchmark.config import BenchmarkConfig, load_benchmark_config
from startup_verify.benchmark.experiments.e0_baseline import run_e0_baseline
from startup_verify.benchmark.experiments.e1_capacity import run_e1_capacity
from startup_verify.benchmark.experiments.e2_docker import run_docker_worker_check
from startup_verify.benchmark.isolation import measure_idle_baseline
from startup_verify.benchmark.render_report import render_technical_report
from startup_verify.benchmark.resource_analysis import build_resource_analysis
from startup_verify.benchmark.metrics import host_resource_delta, host_snapshot
from startup_verify.benchmark.report import append_experiment, new_report, write_latest_symlink_copy, write_report

logger = logging.getLogger(__name__)


def _host_delta_from_exp(exp: Dict[str, Any]) -> Dict[str, Any] | None:
    delta = exp.get("host_delta")
    if isinstance(delta, dict) and delta.get("available"):
        return delta
    return None


def _summarize(report: Dict[str, Any]) -> Dict[str, Any]:
    summary: Dict[str, Any] = {"experiment_count": len(report.get("experiments") or [])}
    suite_delta = report.get("host_suite_delta")
    if isinstance(suite_delta, dict) and suite_delta.get("available"):
        summary["host_suite_delta"] = suite_delta

    host_by_experiment: Dict[str, Any] = {}
    for exp in report.get("experiments") or []:
        exp_id = str(exp.get("id") or "")
        delta = _host_delta_from_exp(exp)
        if delta and exp_id:
            host_by_experiment[exp_id] = delta
        if exp.get("id") == "E0-1b":
            summary["matched_device_count"] = exp.get("matched_count")
            summary["configured_device_count"] = exp.get("configured_count")
        if exp.get("id") == "E1-2" and not exp.get("skipped"):
            levels = exp.get("levels") or []
            if levels:
                summary["ocr_concurrency_p95_ms"] = {
                    str(item.get("concurrency")): (item.get("latency_ms") or {}).get("p95_ms")
                    for item in levels
                }
        if exp.get("id") == "E1-4b" and not exp.get("skipped"):
            levels = exp.get("levels") or []
            if levels:
                summary["screencap_concurrency_p95_ms"] = {
                    str(item.get("concurrency")): (item.get("latency_ms") or {}).get("p95_ms")
                    for item in levels
                }
    if host_by_experiment:
        summary["host_delta_by_experiment"] = host_by_experiment
    if not summary.get("matched_device_count"):
        scale = report.get("scale_round") or {}
        online = int(scale.get("adb_online_count") or 0)
        if online and not scale.get("count_mismatch"):
            summary["matched_device_count"] = online
            summary["configured_device_count"] = int(scale.get("expected_device_count") or online)
    return summary


def _apply_resource_summary(summary: Dict[str, Any], analysis: Dict[str, Any]) -> None:
    summary["resource_analysis"] = {
        "concurrency_resource_matrix": analysis.get("concurrency_resource_matrix"),
        "container_worker_scale": analysis.get("container_worker_scale"),
        "container_scheme_comparison": analysis.get("container_scheme_comparison"),
        "capacity_estimate": analysis.get("capacity_estimate"),
        "result_scopes": (analysis.get("capacity_estimate") or {}).get("result_scopes"),
        "peak_increment_summary": analysis.get("peak_increment_summary"),
        "vs_desktop_baseline": analysis.get("vs_desktop_baseline"),
    }
    summary["peak_increment_summary"] = analysis.get("peak_increment_summary")
    summary["vs_desktop_baseline"] = analysis.get("vs_desktop_baseline")
    capacity = analysis.get("capacity_estimate") or {}
    if capacity.get("primary_bottleneck"):
        summary["primary_resource_bottleneck"] = capacity.get("primary_bottleneck")
    matrix = analysis.get("concurrency_resource_matrix") or []
    if matrix:
        summary["performance_vs_resources"] = [
            {
                "workload": row.get("workload"),
                "concurrency": row.get("concurrency"),
                "latency_p95_ms": row.get("latency_p95_ms"),
                "cpu_percent_peak": row.get("cpu_percent_peak"),
                "memory_used_gb_peak": row.get("memory_used_gb_peak"),
            }
            for row in matrix
        ]


def run_benchmark_suite(
    cfg: BenchmarkConfig,
    *,
    phase: str = "all",
    scale_n: int = 0,
    scheme_id: str = "S1",
    scale_fold: int = 0,
) -> Dict[str, Any]:
    phase = (phase or "all").strip().lower()
    suite_name = f"device_scale_lab_{phase}"
    if scale_n > 0:
        suite_name = f"device_scale_lab_{scheme_id.lower()}_n{scale_n}"
    report = new_report(cfg, suite=suite_name)
    if scale_n > 0:
        from startup_verify.benchmark.config import scale_fold_count
        from startup_verify.benchmark.experiments.adb_utils import discover_online_devices

        fold = max(1, int(scale_fold or 1))
        fold_total = scale_fold_count(cfg.raw)
        if fold > fold_total:
            raise ValueError(f"scale fold F{fold} exceeds configured F1～F{fold_total}")
        online = discover_online_devices()
        report["scale_round"] = {
            "scheme_id": scheme_id,
            "expected_device_count": scale_n,
            "fold": fold,
            "fold_label": f"F{fold}",
            "fold_total": fold_total,
            "adb_online_devices": online,
            "adb_online_count": len(online),
            "device_discovery": "adb_devices",
        }
        if len(online) != scale_n:
            report["scale_round"]["count_mismatch"] = True
            logger.warning(
                "[lab] scale N=%d but adb shows %d device(s): %s",
                scale_n,
                len(online),
                online,
            )
    report["isolation"] = measure_idle_baseline(cfg)
    try:
        from startup_verify.benchmark.desktop_baseline import default_desktop_baseline_path, load_desktop_baseline

        desktop_path = default_desktop_baseline_path()
        desktop = load_desktop_baseline(desktop_path)
        report["desktop_baseline_ref"] = {
            "path": str(desktop_path),
            "label": desktop.get("label"),
            "collected_at": desktop.get("collected_at"),
            "host_net_of_cursor_dingtalk": desktop.get("host_net_of_cursor_dingtalk"),
            "host_total": desktop.get("host_total") or desktop.get("idle_20s"),
        }
    except FileNotFoundError as exc:
        logger.warning("[lab] %s", exc)
        report["desktop_baseline_ref"] = {"available": False, "reason": str(exc)}
    host_start = host_snapshot()
    report["host"] = host_start

    iso = dict((cfg.raw.get("isolation") or {}))
    cooldown = max(0, float(iso.get("cooldown_between_phases_sec", 10)))

    if phase in ("all", "e0", "phase0"):
        logger.info("[lab] === Phase E0 baseline ===")
        for item in run_e0_baseline(cfg):
            append_experiment(report, item)
        if cooldown and phase == "all":
            import time

            time.sleep(cooldown)

    if phase in ("all", "e1", "phase1"):
        logger.info("[lab] === Phase E1 capacity ===")
        for item in run_e1_capacity(cfg):
            append_experiment(report, item)

    if phase in ("all", "e2", "phase2", "docker"):
        logger.info("[lab] === Phase E2 docker worker ===")
        append_experiment(report, run_docker_worker_check(cfg))

    host_end = host_snapshot()
    report["host_end"] = host_end
    report["host_suite_delta"] = host_resource_delta(host_start, host_end)
    report["resource_analysis"] = build_resource_analysis(report, cfg)
    report["summary"] = _summarize(report)
    _apply_resource_summary(report["summary"], report["resource_analysis"])
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    out_dir = cfg.output_dir
    report_name = f"report_{phase}_{ts}.json"
    if scale_n > 0:
        fold = int((report.get("scale_round") or {}).get("fold") or 1)
        report_name = f"report_{scheme_id.lower()}_n{scale_n}_f{fold}_{ts}.json"
    report_path = write_report(report, out_dir, name=report_name)
    latest = write_latest_symlink_copy(report_path, out_dir)
    report["report_path"] = str(report_path)
    report["latest_path"] = str(latest)

    # JSON 落盘后再重算 scheme 合并（_discover 读目录内各轮 report_s*_n*.json）
    if scale_n > 0:
        report["resource_analysis"] = build_resource_analysis(report, cfg)
        report["summary"] = _summarize(report)
        _apply_resource_summary(report["summary"], report["resource_analysis"])
        write_report(report, out_dir, name=report_name)

    md_path = out_dir / "技术方案报告.md"
    md_path.write_text(render_technical_report(report), encoding="utf-8")
    report["technical_report_path"] = str(md_path)
    logger.info("[lab] 技术方案报告: %s", md_path)
    logger.info("[lab] report written: %s", report_path)
    return report


def load_and_run(
    config_path: Optional[str] = None,
    *,
    phase: str = "all",
    scale_n: int = 0,
    scheme_id: str = "S1",
    scale_fold: int = 0,
) -> Dict[str, Any]:
    cfg = load_benchmark_config(config_path)
    return run_benchmark_suite(
        cfg,
        phase=phase,
        scale_n=scale_n,
        scheme_id=scheme_id,
        scale_fold=scale_fold,
    )
