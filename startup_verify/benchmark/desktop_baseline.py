# -*- coding: utf-8 -*-
"""Windows 桌面基线（无实验服务）加载与 Cursor/钉钉扣除。"""
from __future__ import annotations

import json
import statistics
import threading
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import psutil

from startup_verify.benchmark.metrics import host_snapshot_quick, summarize_resource_samples

DESKTOP_PROCS = ("Cursor", "DingTalk")
_REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_DESKTOP_BASELINE_PATH = _REPO_ROOT / "tests" / "device_scale_lab" / "host_baseline_desktop.json"


def default_desktop_baseline_path(cfg_raw: Dict[str, Any] | None = None) -> Path:
    lab = (cfg_raw or {}).get("device_scale_lab") or {}
    name = str(lab.get("desktop_baseline_filename") or "host_baseline_desktop.json").strip()
    if name:
        candidate = _REPO_ROOT / "tests" / "device_scale_lab" / name
        if candidate.is_file():
            return candidate
    return DEFAULT_DESKTOP_BASELINE_PATH


def host_cpu_physical_cores(cfg_raw: Dict[str, Any] | None = None) -> int:
    lab = (cfg_raw or {}).get("device_scale_lab") or {}
    return int(lab.get("host_cpu_physical_cores") or 8)


def load_desktop_baseline(path: Path | None = None) -> Dict[str, Any]:
    p = path or default_desktop_baseline_path()
    if not p.is_file():
        raise FileNotFoundError(f"desktop baseline not found: {p}")
    return json.loads(p.read_text(encoding="utf-8"))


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
        }
    per_sample_cpu = [sum(s[k]["cpu_percent"] for k in DESKTOP_PROCS) for s in samples]
    cpu_system = [v / max(1, logical_cpus) for v in per_sample_cpu]
    combined = {
        "memory_mb_peak": round(sum(out[k]["memory_mb_peak"] for k in DESKTOP_PROCS), 1),
        "memory_mb_avg": round(sum(out[k]["memory_mb_avg"] for k in DESKTOP_PROCS), 1),
        "cpu_percent_peak_system": round(max(cpu_system), 2) if cpu_system else 0.0,
        "cpu_percent_avg_system": round(statistics.mean(cpu_system), 2) if cpu_system else 0.0,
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


def sample_host_with_desktop_procs(
    *,
    duration_sec: float = 20.0,
    interval_sec: float = 0.25,
) -> Dict[str, Any]:
    sample_count = max(1, int(duration_sec / interval_sec))
    _warm_process_cpu_counters()
    logical_cpus = int(psutil.cpu_count(logical=True) or 1)

    host_samples: List[Dict[str, Any]] = []
    proc_samples: List[Dict[str, Dict[str, float]]] = []
    for _ in range(sample_count):
        host_samples.append(host_snapshot_quick())
        proc_samples.append(_desktop_proc_sample())
        time.sleep(interval_sec)

    host = summarize_resource_samples(host_samples)
    desktop = _summarize_proc_samples(proc_samples, logical_cpus=logical_cpus)
    net = _summarize_net_samples(host_samples, proc_samples, logical_cpus=logical_cpus)
    combined = desktop["combined"]
    return {
        "host_total": {
            "cpu_percent_avg": host.get("cpu_percent_avg"),
            "cpu_percent_peak": host.get("cpu_percent_peak"),
            "memory_used_gb_avg": host.get("memory_used_gb_avg"),
            "memory_used_gb_peak": host.get("memory_used_gb_peak"),
            "memory_percent_peak": host.get("memory_percent_peak"),
            "memory_available_gb_min": host.get("memory_available_gb_min"),
        },
        "cursor_dingtalk": desktop,
        "host_net_of_cursor_dingtalk": net,
        "cursor_dingtalk_memory_gb_peak": round(combined["memory_mb_peak"] / 1024.0, 3),
        "cursor_dingtalk_memory_gb_avg": round(combined["memory_mb_avg"] / 1024.0, 3),
    }


class HostResourceSamplerNetOfDesktop:
    """压测期间后台采样；每个 tick 动态扣除 Cursor/钉钉后再汇总 peak/avg。"""

    def __init__(self, *, interval_sec: float = 0.25) -> None:
        self._interval_sec = max(0.1, interval_sec)
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._host_samples: List[Dict[str, Any]] = []
        self._proc_samples: List[Dict[str, Dict[str, float]]] = []
        self._logical_cpus = 1

    def start(self) -> None:
        _warm_process_cpu_counters()
        self._logical_cpus = int(psutil.cpu_count(logical=True) or 1)
        self._stop.clear()
        self._host_samples = []
        self._proc_samples = []
        self._thread = threading.Thread(
            target=self._loop,
            name="host-resource-sampler-net-desktop",
            daemon=True,
        )
        self._thread.start()

    def _loop(self) -> None:
        while not self._stop.is_set():
            self._host_samples.append(host_snapshot_quick())
            self._proc_samples.append(_desktop_proc_sample())
            self._stop.wait(self._interval_sec)

    def stop(self) -> Dict[str, Any]:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=2.0)
        host = summarize_resource_samples(self._host_samples)
        if not host.get("available"):
            return host
        desktop = _summarize_proc_samples(self._proc_samples, logical_cpus=self._logical_cpus)
        net = _summarize_net_samples(
            self._host_samples,
            self._proc_samples,
            logical_cpus=self._logical_cpus,
        )
        return {
            "available": True,
            "sample_count": len(self._host_samples),
            "cpu_percent_avg": host.get("cpu_percent_avg"),
            "cpu_percent_peak": host.get("cpu_percent_peak"),
            "memory_used_gb_avg": host.get("memory_used_gb_avg"),
            "memory_used_gb_peak": host.get("memory_used_gb_peak"),
            "memory_percent_peak": host.get("memory_percent_peak"),
            "memory_available_gb_min": host.get("memory_available_gb_min"),
            "host_total": {
                "cpu_percent_avg": host.get("cpu_percent_avg"),
                "cpu_percent_peak": host.get("cpu_percent_peak"),
                "memory_used_gb_avg": host.get("memory_used_gb_avg"),
                "memory_used_gb_peak": host.get("memory_used_gb_peak"),
                "memory_percent_peak": host.get("memory_percent_peak"),
                "memory_available_gb_min": host.get("memory_available_gb_min"),
            },
            "cursor_dingtalk": desktop,
            "host_net_of_cursor_dingtalk": net,
            "cursor_deduction_method_zh": (
                "每个采样点：宿主机 − 当时所有 Cursor/钉钉进程 RSS；"
                "再对 net 序列取 peak/avg（非固定 MB）"
            ),
        }


def net_from_gross_using_cursor_ding(
    *,
    cpu_percent_peak: Optional[float],
    cpu_percent_avg: Optional[float],
    memory_used_gb_peak: Optional[float],
    memory_used_gb_avg: Optional[float],
    cursor_ding: Dict[str, Any],
) -> Dict[str, Any]:
    combined = (cursor_ding or {}).get("combined") or {}
    cd_cpu_peak = float(combined.get("cpu_percent_peak_system") or 0)
    cd_cpu_avg = float(combined.get("cpu_percent_avg_system") or 0)
    cd_mem_peak = float(combined.get("memory_mb_peak") or 0) / 1024.0
    cd_mem_avg = float(combined.get("memory_mb_avg") or 0) / 1024.0

    def _sub(total: Optional[float], part: float, *, ndigits: int = 3) -> Optional[float]:
        if not isinstance(total, (int, float)):
            return None
        return round(max(0.0, float(total) - part), ndigits)

    return {
        "cpu_percent_peak": _sub(cpu_percent_peak, cd_cpu_peak, ndigits=2),
        "cpu_percent_avg": _sub(cpu_percent_avg, cd_cpu_avg, ndigits=2),
        "memory_used_gb_peak": _sub(memory_used_gb_peak, cd_mem_peak, ndigits=3),
        "memory_used_gb_avg": _sub(memory_used_gb_avg, cd_mem_avg, ndigits=3),
    }


def increment_net(
    observed: Dict[str, Any],
    baseline: Dict[str, Any],
) -> Dict[str, Any]:
    """净增 = 观测 − 初始基线。

    内存净增「均」也减去基线**峰值**，与净增「峰」共用同一基线锚点，
    避免两次独立 20s 采样各自峰/均相减时出现净增均 > 净增峰。
    （CPU 仍用峰−峰、均−均；同会话内 CPU 峰/均差通常足够大，不易倒置。）
    """

    def _delta(
        obs_key: str,
        base_key: str,
        *,
        ndigits: int = 3,
    ) -> Optional[float]:
        obs = observed.get(obs_key)
        base = baseline.get(base_key)
        if isinstance(obs, (int, float)) and isinstance(base, (int, float)):
            return round(max(0.0, float(obs) - float(base)), ndigits)
        return None

    mem_base_peak = baseline.get("memory_used_gb_peak")
    mem_obs_avg = observed.get("memory_used_gb_avg")
    mem_avg_inc: Optional[float] = None
    if isinstance(mem_obs_avg, (int, float)) and isinstance(mem_base_peak, (int, float)):
        mem_avg_inc = round(max(0.0, float(mem_obs_avg) - float(mem_base_peak)), 3)

    return {
        "cpu_percent_peak": _delta("cpu_percent_peak", "cpu_percent_peak", ndigits=2),
        "cpu_percent_avg": _delta("cpu_percent_avg", "cpu_percent_avg", ndigits=2),
        "memory_used_gb_peak": _delta("memory_used_gb_peak", "memory_used_gb_peak", ndigits=3),
        "memory_used_gb_avg": mem_avg_inc,
    }


def desktop_baseline_net(desktop: Dict[str, Any]) -> Dict[str, Any]:
    net = desktop.get("host_net_of_cursor_dingtalk") or {}
    rec = desktop.get("recommended_baseline_for_experiments") or {}
    return {
        "cpu_percent_peak": net.get("cpu_percent_peak") or rec.get("windows_system_cpu_percent_peak"),
        "cpu_percent_avg": net.get("cpu_percent_avg") or rec.get("windows_system_cpu_percent_avg"),
        "memory_used_gb_peak": net.get("memory_used_gb_peak") or rec.get("windows_system_memory_gb_peak"),
        "memory_used_gb_avg": net.get("memory_used_gb_avg") or rec.get("windows_system_memory_gb_avg"),
    }


def build_vs_desktop_summary(
    *,
    desktop: Dict[str, Any],
    isolation: Dict[str, Any],
    measured_levels: List[Dict[str, Any]],
    scale_round: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    baseline_net = desktop_baseline_net(desktop)
    iso_net = (isolation or {}).get("host_net_of_cursor_dingtalk") or {}
    iso_total = (isolation or {}).get("host_total") or (isolation or {}).get("idle_during") or {}
    cursor_ding = (isolation or {}).get("cursor_dingtalk") or {}

    scheme_online_net = iso_net if iso_net.get("memory_used_gb_peak") is not None else net_from_gross_using_cursor_ding(
        cpu_percent_peak=iso_total.get("cpu_percent_peak"),
        cpu_percent_avg=iso_total.get("cpu_percent_avg"),
        memory_used_gb_peak=iso_total.get("memory_used_gb_peak"),
        memory_used_gb_avg=iso_total.get("memory_used_gb_avg"),
        cursor_ding=cursor_ding,
    )

    scheme_row = {
        "state": "scheme_online_idle",
        "note_zh": "N 台设备已在线、尚未跑 workload（压测开头采样）",
        "host_total": {
            "cpu_percent_peak": iso_total.get("cpu_percent_peak"),
            "cpu_percent_avg": iso_total.get("cpu_percent_avg"),
            "memory_used_gb_peak": iso_total.get("memory_used_gb_peak"),
            "memory_used_gb_avg": iso_total.get("memory_used_gb_avg"),
            "memory_percent_peak": iso_total.get("memory_percent_peak"),
        },
        "host_net_of_cursor_dingtalk": scheme_online_net,
        "increment_vs_desktop_net": increment_net(scheme_online_net, baseline_net),
    }

    workload_rows: List[Dict[str, Any]] = []
    seen: set[tuple[Any, Any]] = set()
    for row in measured_levels:
        if row.get("workload") == "screencap_ocr":
            continue
        key = (row.get("workload"), row.get("concurrency"))
        if key in seen:
            continue
        seen.add(key)
        gross = {
            "cpu_percent_peak": row.get("cpu_percent_peak"),
            "cpu_percent_avg": row.get("cpu_percent_avg"),
            "memory_used_gb_peak": row.get("memory_used_gb_peak"),
            "memory_used_gb_avg": row.get("memory_used_gb_avg"),
        }
        row_net = row.get("host_net_of_cursor_dingtalk")
        if isinstance(row_net, dict) and row_net.get("memory_used_gb_peak") is not None:
            net = dict(row_net)
        else:
            row_cursor = row.get("cursor_dingtalk") or cursor_ding
            net = net_from_gross_using_cursor_ding(**gross, cursor_ding=row_cursor)
        workload_rows.append(
            {
                "workload": row.get("workload"),
                "concurrency": row.get("concurrency"),
                "host_total": gross,
                "host_net_of_cursor_dingtalk": net,
                "increment_vs_desktop_net": increment_net(net, baseline_net),
                "increment_vs_scheme_online_net": increment_net(net, scheme_online_net),
                "latency_p95_ms": row.get("latency_p95_ms"),
                "wall_sec": row.get("wall_sec"),
            }
        )

    n_devices = (scale_round or {}).get("adb_online_count")
    cd_combined = (cursor_ding or {}).get("combined") or {}
    return {
        "method_zh": (
            "主对比：启动 N 台设备后的净增 CPU/内存（峰值+均值）− 初始桌面净基线。"
            "初始 = Windows 未开 MuMu/实验服务（host_baseline_desktop.json，逐采样扣 Cursor+钉钉）。"
            "内存净增均 = 方案内存均 − 初始内存峰（与净增峰同锚点，保证净增峰≥净增均）。"
            "Cursor/钉钉扣除为**动态**：每个采样点按当时进程 RSS 求和扣除，非固定 MB。"
            "次对比 increment_vs_scheme_online_net 仅看 workload 在设备已在线之上的增量。"
        ),
        "cursor_deduction_method_zh": (
            "每个采样点 (宿主机 − 当时 Cursor/钉钉 RSS)，再汇总 peak/avg；"
            "初始基线、每次压测 isolation、各 workload 采样均同口径"
        ),
        "cursor_dingtalk_at_scheme_online": cursor_ding,
        "cursor_memory_gb_peak_at_scheme_online": round(
            float(cd_combined.get("memory_mb_peak") or 0) / 1024.0,
            3,
        ),
        "cursor_memory_gb_avg_at_scheme_online": round(
            float(cd_combined.get("memory_mb_avg") or 0) / 1024.0,
            3,
        ),
        "desktop_baseline_label": desktop.get("label"),
        "desktop_baseline_collected_at": desktop.get("collected_at"),
        "desktop_baseline_net": baseline_net,
        "desktop_baseline_host_total": desktop.get("host_total") or desktop.get("idle_20s"),
        "scheme_device_count": n_devices,
        "scheme_online_idle": scheme_row,
        "workloads": workload_rows,
    }
