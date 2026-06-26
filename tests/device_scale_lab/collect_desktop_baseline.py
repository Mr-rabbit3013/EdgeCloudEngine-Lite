# -*- coding: utf-8 -*-
"""采集 Windows 桌面空闲基线：峰值 + 均值，并单独统计 Cursor / 钉钉后扣除。"""
from __future__ import annotations

import argparse
import json
import statistics
import subprocess
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List

import psutil

from startup_verify.benchmark.metrics import host_snapshot, host_snapshot_quick, summarize_resource_samples

DESKTOP_PROCS = ("Cursor", "DingTalk")
DEFAULT_OUT = Path(__file__).resolve().parent / "host_baseline_desktop.json"


def _match_proc(name: str, key: str) -> bool:
    return key.lower() in (name or "").lower()


def _warm_process_cpu_counters() -> None:
    psutil.cpu_percent(interval=None)
    for proc in psutil.process_iter(["name"]):
        try:
            proc.cpu_percent(None)
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            pass


def _desktop_proc_sample() -> Dict[str, Dict[str, float]]:
    agg: Dict[str, Dict[str, float]] = {
        k: {"rss_mb": 0.0, "cpu_percent": 0.0, "count": 0} for k in DESKTOP_PROCS
    }
    for proc in psutil.process_iter(["name", "memory_info"]):
        name = proc.info["name"] or ""
        for key in DESKTOP_PROCS:
            if not _match_proc(name, key):
                continue
            try:
                rss = proc.info["memory_info"].rss / (1024 * 1024)
                cpu = proc.cpu_percent(None)
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                continue
            agg[key]["rss_mb"] += rss
            agg[key]["cpu_percent"] += cpu
            agg[key]["count"] += 1
    return agg


def _summarize_proc_samples(
    samples: List[Dict[str, Dict[str, float]]],
    *,
    logical_cpus: int,
) -> Dict[str, Any]:
    out: Dict[str, Any] = {}
    for key in DESKTOP_PROCS:
        rss_vals = [s[key]["rss_mb"] for s in samples]
        cpu_vals = [s[key]["cpu_percent"] for s in samples]
        out[key] = {
            "count": int(samples[-1][key]["count"]) if samples else 0,
            "memory_mb_peak": round(max(rss_vals), 1) if rss_vals else 0.0,
            "memory_mb_avg": round(statistics.mean(rss_vals), 1) if rss_vals else 0.0,
            "cpu_percent_peak_raw": round(max(cpu_vals), 2) if cpu_vals else 0.0,
            "cpu_percent_avg_raw": round(statistics.mean(cpu_vals), 2) if cpu_vals else 0.0,
        }
    per_sample_cpu = [sum(s[k]["cpu_percent"] for k in DESKTOP_PROCS) for s in samples]
    cpu_system = [v / max(1, logical_cpus) for v in per_sample_cpu]
    combined = {
        "memory_mb_peak": round(sum(out[k]["memory_mb_peak"] for k in DESKTOP_PROCS), 1),
        "memory_mb_avg": round(sum(out[k]["memory_mb_avg"] for k in DESKTOP_PROCS), 1),
        "cpu_percent_peak_system": round(max(cpu_system), 2) if cpu_system else 0.0,
        "cpu_percent_avg_system": round(statistics.mean(cpu_system), 2) if cpu_system else 0.0,
        "cpu_percent_peak_raw_sum": round(max(per_sample_cpu), 2) if per_sample_cpu else 0.0,
        "cpu_percent_avg_raw_sum": round(statistics.mean(per_sample_cpu), 2) if per_sample_cpu else 0.0,
    }
    return {"processes": out, "combined": combined}


def _summarize_net_samples(
    host_samples: List[Dict[str, Any]],
    proc_samples: List[Dict[str, Dict[str, float]]],
    *,
    logical_cpus: int,
) -> Dict[str, Any]:
    cpu_net: List[float] = []
    mem_net: List[float] = []
    for host, proc in zip(host_samples, proc_samples):
        host_cpu = host.get("cpu_percent")
        host_mem = host.get("memory_used_gb")
        desktop_cpu = sum(proc[k]["cpu_percent"] for k in DESKTOP_PROCS) / max(1, logical_cpus)
        desktop_mem = sum(proc[k]["rss_mb"] for k in DESKTOP_PROCS) / 1024.0
        if isinstance(host_cpu, (int, float)):
            cpu_net.append(max(0.0, float(host_cpu) - desktop_cpu))
        if isinstance(host_mem, (int, float)):
            mem_net.append(max(0.0, float(host_mem) - desktop_mem))
    return {
        "cpu_percent_peak": round(max(cpu_net), 2) if cpu_net else None,
        "cpu_percent_avg": round(statistics.mean(cpu_net), 2) if cpu_net else None,
        "memory_used_gb_peak": round(max(mem_net), 3) if mem_net else None,
        "memory_used_gb_avg": round(statistics.mean(mem_net), 3) if mem_net else None,
    }


def collect_baseline(
    *,
    duration_sec: float = 20.0,
    interval_sec: float = 0.25,
    label: str = "windows_desktop_baseline_v2",
    note_zh: str = "方案1服务已关闭；Cursor+钉钉单独统计并从总量扣除，供后续实验对比",
) -> Dict[str, Any]:
    sample_count = max(1, int(duration_sec / interval_sec))
    _warm_process_cpu_counters()

    host_samples: List[Dict[str, Any]] = []
    proc_samples: List[Dict[str, Dict[str, float]]] = []
    for _ in range(sample_count):
        host_samples.append(host_snapshot_quick())
        proc_samples.append(_desktop_proc_sample())
        time.sleep(interval_sec)

    host = summarize_resource_samples(host_samples)
    logical_cpus = int(psutil.cpu_count(logical=True) or 1)
    desktop = _summarize_proc_samples(proc_samples, logical_cpus=logical_cpus)
    net = _summarize_net_samples(host_samples, proc_samples, logical_cpus=logical_cpus)
    instant = host_snapshot(cpu_sample_interval_sec=0.5)

    combined = desktop["combined"]
    desktop_mem_avg_gb = combined["memory_mb_avg"] / 1024.0
    desktop_mem_peak_gb = combined["memory_mb_peak"] / 1024.0
    desktop_cpu_avg = combined["cpu_percent_avg_system"]
    desktop_cpu_peak = combined["cpu_percent_peak_system"]

    total_cpu_avg = host.get("cpu_percent_avg")
    total_cpu_peak = host.get("cpu_percent_peak")
    total_mem_avg = host.get("memory_used_gb_avg")
    total_mem_peak = host.get("memory_used_gb_peak")

    adb_lines: List[str] = []
    try:
        adb_out = subprocess.run(["adb", "devices"], capture_output=True, text=True, timeout=10)
        adb_lines = [ln.strip() for ln in adb_out.stdout.strip().splitlines()[1:] if ln.strip()]
    except (FileNotFoundError, subprocess.TimeoutExpired, OSError):
        adb_lines = []

    docker_running = False
    try:
        docker_out = subprocess.run(["docker", "info"], capture_output=True, text=True, timeout=10)
        docker_running = docker_out.returncode == 0
    except (FileNotFoundError, subprocess.TimeoutExpired, OSError):
        docker_running = False

    return {
        "label": label,
        "note_zh": note_zh,
        "collected_at": datetime.now(timezone.utc).isoformat(),
        "experiment_services": {
            "adb_devices": adb_lines,
            "docker_running": docker_running,
        },
        "instant": instant,
        "idle_20s": host,
        "host_total": {
            "cpu_percent_avg": total_cpu_avg,
            "cpu_percent_peak": total_cpu_peak,
            "memory_used_gb_avg": total_mem_avg,
            "memory_used_gb_peak": total_mem_peak,
            "memory_available_gb_min": host.get("memory_available_gb_min"),
            "memory_percent_peak": host.get("memory_percent_peak"),
            "memory_total_gb": host_samples[0].get("memory_total_gb") if host_samples else None,
        },
        "cursor_dingtalk": {
            **desktop,
            "combined_memory_gb_avg": round(desktop_mem_avg_gb, 3),
            "combined_memory_gb_peak": round(desktop_mem_peak_gb, 3),
        },
        "host_net_of_cursor_dingtalk": {
            "method_zh": (
                "净占用 = 每个采样点 (宿主机 − Cursor − 钉钉)，再汇总峰值/均值；"
                "CPU 按进程 cpu_percent 之和 ÷ 逻辑核数 换算为系统占比"
            ),
            **net,
        },
        "recommended_baseline_for_experiments": {
            "os_and_desktop_apps_memory_gb_peak": round(desktop_mem_peak_gb, 3),
            "os_and_desktop_apps_memory_gb_avg": round(desktop_mem_avg_gb, 3),
            "os_and_desktop_apps_cpu_percent_peak": desktop_cpu_peak,
            "os_and_desktop_apps_cpu_percent_avg": desktop_cpu_avg,
            "windows_system_memory_gb_peak": net.get("memory_used_gb_peak"),
            "windows_system_memory_gb_avg": net.get("memory_used_gb_avg"),
            "windows_system_cpu_percent_peak": net.get("cpu_percent_peak"),
            "windows_system_cpu_percent_avg": net.get("cpu_percent_avg"),
        },
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="采集 Windows 桌面空闲基线")
    parser.add_argument("--duration", type=float, default=20.0)
    parser.add_argument("--interval", type=float, default=0.25)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    args = parser.parse_args()

    payload = collect_baseline(duration_sec=args.duration, interval_sec=args.interval)
    args.out.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(payload, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
