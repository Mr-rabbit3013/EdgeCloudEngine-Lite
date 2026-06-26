# -*- coding: utf-8 -*-
"""实验隔离：测量宿主机空闲基线，从结果中扣除 Windows 背景波动。"""
from __future__ import annotations

import logging
from typing import Any, Dict

from startup_verify.benchmark.config import BenchmarkConfig
from startup_verify.benchmark.desktop_baseline import sample_host_with_desktop_procs
from startup_verify.benchmark.metrics import host_snapshot

logger = logging.getLogger(__name__)


def measure_idle_baseline(cfg: BenchmarkConfig) -> Dict[str, Any]:
    iso = dict((cfg.raw.get("isolation") or {}))
    duration_sec = max(5.0, float(iso.get("idle_baseline_sec", 20)))
    interval = cfg.resource_limits.host_sample_interval_sec
    max_bg_cpu = float(iso.get("max_background_cpu_percent", 20.0))

    logger.info(
        "[lab] 采样 %.0fs：设备已在线时的宿主机资源（含 Cursor/钉钉拆分；非 Windows 无方案基线）",
        duration_sec,
    )
    sampled = sample_host_with_desktop_procs(duration_sec=duration_sec, interval_sec=interval)
    during = {
        "available": True,
        "sample_count": max(1, int(duration_sec / interval)),
        **sampled["host_total"],
    }
    snap = host_snapshot(cpu_sample_interval_sec=0.5)

    cpu_peak = during.get("cpu_percent_peak")
    noisy = isinstance(cpu_peak, (int, float)) and float(cpu_peak) > max_bg_cpu

    result: Dict[str, Any] = {
        "duration_sec": duration_sec,
        "max_background_cpu_percent": max_bg_cpu,
        "host_at_idle_end": snap,
        "idle_during": during,
        "host_total": sampled["host_total"],
        "cursor_dingtalk": sampled["cursor_dingtalk"],
        "host_net_of_cursor_dingtalk": sampled["host_net_of_cursor_dingtalk"],
        "host_too_noisy": noisy,
    }
    if noisy:
        result["warning_zh"] = (
            f"空闲期间 CPU 峰值 {cpu_peak}% 超过阈值 {max_bg_cpu}%，"
            "建议关闭无关应用或使用专用实验机，否则数据易受本机其他服务干扰。"
        )
        logger.warning("[lab] %s", result["warning_zh"])
    return result


def net_resource_cost(
    experiment_cost: Dict[str, Any],
    idle_during: Dict[str, Any],
) -> Dict[str, Any]:
    """实验资源损耗减去空闲基线，得到更接近「实验本身」的净增量。"""
    if not experiment_cost or not idle_during.get("available"):
        return {"available": False, "reason": "missing experiment or idle baseline"}

    idle_cpu_peak = float(idle_during.get("cpu_percent_peak") or idle_during.get("cpu_percent_avg") or 0)
    idle_cpu_avg = float(idle_during.get("cpu_percent_avg") or 0)
    idle_mem_peak = float(idle_during.get("memory_used_gb_peak") or idle_during.get("memory_used_gb_avg") or 0)
    idle_mem_avg = float(idle_during.get("memory_used_gb_avg") or 0)

    def _net(peak_key: str, avg_key: str) -> Dict[str, Any]:
        peak = experiment_cost.get(peak_key)
        avg = experiment_cost.get(avg_key)
        out: Dict[str, Any] = {}
        if isinstance(peak, (int, float)):
            out["peak_net"] = round(max(0.0, float(peak) - idle_cpu_peak), 2)
        if isinstance(avg, (int, float)):
            out["avg_net"] = round(max(0.0, float(avg) - idle_cpu_avg), 2)
        return out

    mem_peak = experiment_cost.get("memory_used_gb_peak_during")
    mem_net = None
    if isinstance(mem_peak, (int, float)):
        mem_net = round(max(0.0, float(mem_peak) - idle_mem_peak), 3)

    return {
        "available": True,
        "idle_cpu_percent_peak": idle_cpu_peak,
        "idle_cpu_percent_avg": idle_cpu_avg,
        "idle_memory_used_gb_peak": idle_mem_peak,
        "idle_memory_used_gb_avg": idle_mem_avg,
        "cpu_net": _net("cpu_percent_peak_during", "cpu_percent_avg_during"),
        "memory_used_gb_peak_net": mem_net,
        "method_zh": "净增量 = 实验期间峰值 − 空闲基线峰值（容量规划按峰值，非均值）",
    }
