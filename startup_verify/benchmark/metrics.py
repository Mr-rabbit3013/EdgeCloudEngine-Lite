# -*- coding: utf-8 -*-
from __future__ import annotations

import platform
import statistics
import threading
import time
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FuturesTimeoutError
from datetime import datetime, timezone
from typing import Any, Callable, Dict, List, Optional, TypeVar

T = TypeVar("T")


def percentile(values: List[float], pct: float) -> Optional[float]:
    if not values:
        return None
    if len(values) == 1:
        return float(values[0])
    ordered = sorted(values)
    k = (len(ordered) - 1) * (pct / 100.0)
    f = int(k)
    c = min(f + 1, len(ordered) - 1)
    if f == c:
        return float(ordered[f])
    return float(ordered[f] + (ordered[c] - ordered[f]) * (k - f))


def latency_summary_ms(samples_ms: List[float]) -> Dict[str, Any]:
    if not samples_ms:
        return {"count": 0, "p50_ms": None, "p95_ms": None, "mean_ms": None, "min_ms": None, "max_ms": None}
    return {
        "count": len(samples_ms),
        "p50_ms": round(percentile(samples_ms, 50) or 0, 2),
        "p95_ms": round(percentile(samples_ms, 95) or 0, 2),
        "mean_ms": round(statistics.mean(samples_ms), 2),
        "min_ms": round(min(samples_ms), 2),
        "max_ms": round(max(samples_ms), 2),
    }


class Timer:
    def __init__(self) -> None:
        self._start = time.perf_counter()

    def elapsed_ms(self) -> float:
        return (time.perf_counter() - self._start) * 1000.0


def run_call_with_timeout(fn: Callable[[], T], timeout_sec: float) -> tuple[T | None, str | None]:
    """Run fn in a worker thread; return (result, error). error is set on timeout or exception."""
    if timeout_sec <= 0:
        try:
            return fn(), None
        except Exception as exc:
            return None, str(exc)
    pool = ThreadPoolExecutor(max_workers=1)
    future = pool.submit(fn)
    try:
        result = future.result(timeout=timeout_sec)
        pool.shutdown(wait=True, cancel_futures=False)
        return result, None
    except FuturesTimeoutError:
        pool.shutdown(wait=False, cancel_futures=True)
        return None, f"timeout after {timeout_sec}s"
    except Exception as exc:
        pool.shutdown(wait=True, cancel_futures=False)
        return None, str(exc)


def host_snapshot(*, cpu_sample_interval_sec: float = 0.5) -> Dict[str, Any]:
    snap: Dict[str, Any] = {
        "collected_at": datetime.now(timezone.utc).isoformat(),
        "platform": platform.platform(),
        "python": platform.python_version(),
        "processor": platform.processor(),
        "machine": platform.machine(),
    }
    try:
        import psutil

        vm = psutil.virtual_memory()
        snap["cpu_count_logical"] = psutil.cpu_count(logical=True)
        snap["cpu_count_physical"] = psutil.cpu_count(logical=False)
        snap["memory_total_gb"] = round(vm.total / (1024 ** 3), 2)
        snap["memory_available_gb"] = round(vm.available / (1024 ** 3), 2)
        snap["memory_used_gb"] = round((vm.total - vm.available) / (1024 ** 3), 2)
        snap["memory_percent"] = round(vm.percent, 2)
        snap["cpu_percent"] = round(psutil.cpu_percent(interval=cpu_sample_interval_sec), 2)
    except ImportError:
        snap["psutil"] = "not_installed"
    return snap


def host_snapshot_quick() -> Dict[str, Any]:
    """Non-blocking snapshot for background sampling (cpu_percent interval=None)."""
    snap: Dict[str, Any] = {"collected_at": datetime.now(timezone.utc).isoformat()}
    try:
        import psutil

        vm = psutil.virtual_memory()
        snap["memory_total_gb"] = round(vm.total / (1024 ** 3), 2)
        snap["memory_available_gb"] = round(vm.available / (1024 ** 3), 2)
        snap["memory_used_gb"] = round((vm.total - vm.available) / (1024 ** 3), 2)
        snap["memory_percent"] = round(vm.percent, 2)
        snap["cpu_percent"] = round(psutil.cpu_percent(interval=None), 2)
    except ImportError:
        snap["psutil"] = "not_installed"
    return snap


def summarize_resource_samples(samples: List[Dict[str, Any]]) -> Dict[str, Any]:
    usable = [s for s in samples if s.get("psutil") != "not_installed"]
    if not usable:
        return {"available": False, "reason": "no samples or psutil not installed"}

    def _nums(key: str) -> List[float]:
        out: List[float] = []
        for item in usable:
            val = item.get(key)
            if isinstance(val, (int, float)):
                out.append(float(val))
        return out

    cpu_vals = _nums("cpu_percent")
    mem_used = _nums("memory_used_gb")
    mem_avail = _nums("memory_available_gb")
    mem_pct = _nums("memory_percent")
    summary: Dict[str, Any] = {
        "available": True,
        "sample_count": len(usable),
        "cpu_percent_peak": round(max(cpu_vals), 2) if cpu_vals else None,
        "cpu_percent_avg": round(statistics.mean(cpu_vals), 2) if cpu_vals else None,
        "memory_used_gb_peak": round(max(mem_used), 2) if mem_used else None,
        "memory_used_gb_avg": round(statistics.mean(mem_used), 2) if mem_used else None,
        "memory_available_gb_min": round(min(mem_avail), 2) if mem_avail else None,
        "memory_percent_peak": round(max(mem_pct), 2) if mem_pct else None,
    }
    return summary


class HostResourceSampler:
    """Background poll of CPU/memory while a workload runs (captures peaks missed by before/after)."""

    def __init__(self, *, interval_sec: float = 0.25) -> None:
        self._interval_sec = max(0.1, interval_sec)
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self.samples: List[Dict[str, Any]] = []

    def start(self) -> None:
        import psutil

        psutil.cpu_percent(interval=None)
        self._stop.clear()
        self.samples = []
        self._thread = threading.Thread(target=self._loop, name="host-resource-sampler", daemon=True)
        self._thread.start()

    def _loop(self) -> None:
        while not self._stop.is_set():
            self.samples.append(host_snapshot_quick())
            self._stop.wait(self._interval_sec)

    def stop(self) -> Dict[str, Any]:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=2.0)
        return summarize_resource_samples(self.samples)


def host_resource_delta(before: Dict[str, Any], after: Dict[str, Any]) -> Dict[str, Any]:
    if before.get("psutil") == "not_installed" or after.get("psutil") == "not_installed":
        return {"available": False, "reason": "psutil not installed"}

    def _delta(key: str) -> Optional[float]:
        b_val = before.get(key)
        a_val = after.get(key)
        if isinstance(b_val, (int, float)) and isinstance(a_val, (int, float)):
            return round(float(a_val) - float(b_val), 2)
        return None

    return {
        "available": True,
        "cpu_percent_delta": _delta("cpu_percent"),
        "memory_available_gb_delta": _delta("memory_available_gb"),
        "memory_used_gb_delta": _delta("memory_used_gb"),
        "memory_percent_delta": _delta("memory_percent"),
    }


class measure_host_resources:
    """Context manager: capture host CPU/memory immediately before and after a workload."""

    def __init__(self, *, cpu_sample_interval_sec: float = 0.5) -> None:
        self._cpu_sample_interval_sec = cpu_sample_interval_sec
        self.before: Dict[str, Any] = {}
        self.after: Dict[str, Any] = {}

    def __enter__(self) -> measure_host_resources:
        self.before = host_snapshot(cpu_sample_interval_sec=self._cpu_sample_interval_sec)
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        self.after = host_snapshot(cpu_sample_interval_sec=self._cpu_sample_interval_sec)

    def as_dict(self) -> Dict[str, Any]:
        delta = host_resource_delta(self.before, self.after)
        payload = {
            "host_before": self.before,
            "host_after": self.after,
            "host_delta": delta,
        }
        payload["resource_cost"] = {
            "memory_used_gb_increase": delta.get("memory_used_gb_delta"),
            "memory_available_gb_decrease": (
                -delta["memory_available_gb_delta"]
                if isinstance(delta.get("memory_available_gb_delta"), (int, float))
                else None
            ),
            "cpu_percent_increase": delta.get("cpu_percent_delta"),
            "memory_percent_increase": delta.get("memory_percent_delta"),
        }
        return payload


def merge_resource_payload(
    host_measure: measure_host_resources,
    *,
    during: Dict[str, Any] | None = None,
) -> Dict[str, Any]:
    payload = host_measure.as_dict()
    if during and during.get("available"):
        payload["host_during"] = during
        payload["resource_cost"]["cpu_percent_peak_during"] = during.get("cpu_percent_peak")
        payload["resource_cost"]["memory_used_gb_peak_during"] = during.get("memory_used_gb_peak")
        payload["resource_cost"]["memory_available_gb_min_during"] = during.get("memory_available_gb_min")
        payload["resource_cost"]["memory_percent_peak_during"] = during.get("memory_percent_peak")
    return payload
