# -*- coding: utf-8 -*-
"""Windows Docker 实验共用：compose 生命周期、探测、指标采样。"""
from __future__ import annotations

import json
import subprocess
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

from startup_verify.benchmark.metrics import HostResourceSampler, measure_host_resources, merge_resource_payload


def repo_root() -> Path:
    return Path(__file__).resolve().parents[3]


def resolve_compose_path(compose_ref: str) -> Path:
    p = Path(compose_ref)
    if p.is_absolute() and p.is_file():
        return p
    candidate = (repo_root() / compose_ref).resolve()
    if candidate.is_file():
        return candidate
    fallback = repo_root() / "startup_verify" / "docker" / "docker-compose.lab.yml"
    return fallback.resolve()


def docker_daemon_ok() -> tuple[bool, str]:
    proc = subprocess.run(
        ["docker", "info"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=30,
        check=False,
    )
    if proc.returncode == 0:
        return True, ""
    err = (proc.stderr or proc.stdout or "docker info failed").strip()
    return False, err[:500]


def compose_down(compose_path: Path, *, profiles: Optional[Sequence[str]] = None) -> None:
    cmd = ["docker", "compose", "-f", str(compose_path), "down", "--remove-orphans"]
    if profiles:
        for p in profiles:
            cmd.extend(["--profile", p])
    subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=180,
        check=False,
    )


def compose_config_ok(compose_path: Path, *, profiles: Optional[Sequence[str]] = None) -> tuple[bool, str]:
    cmd = ["docker", "compose", "-f", str(compose_path), "config"]
    if profiles:
        for p in profiles:
            cmd.extend(["--profile", p])
    proc = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=60,
        check=False,
    )
    if proc.returncode == 0:
        return True, ""
    return False, (proc.stderr or proc.stdout or "compose config failed").strip()[:500]


def compose_up(
    compose_path: Path,
    *,
    services: Optional[Sequence[str]] = None,
    scale: Optional[Dict[str, int]] = None,
    profiles: Optional[Sequence[str]] = None,
    build: bool = True,
) -> Dict[str, Any]:
    cmd = ["docker", "compose", "-f", str(compose_path), "up", "-d"]
    if build:
        cmd.append("--build")
    if profiles:
        for p in profiles:
            cmd.extend(["--profile", p])
    if scale:
        for name, n in scale.items():
            cmd.extend(["--scale", f"{name}={max(1, int(n))}"])
    if services:
        cmd.extend(list(services))
    started = time.perf_counter()
    proc = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=600,
        check=False,
    )
    return {
        "deploy_ok": proc.returncode == 0,
        "deploy_ms": round((time.perf_counter() - started) * 1000, 1),
        "deploy_output": (proc.stdout or proc.stderr or "").strip()[-2000:],
    }


def compose_run_probe(
    compose_path: Path,
    service: str,
    cmd: List[str],
    *,
    profiles: Optional[Sequence[str]] = None,
    timeout: int = 120,
) -> Dict[str, Any]:
    base = ["docker", "compose", "-f", str(compose_path), "run", "--rm", service]
    if profiles:
        for p in profiles:
            base.extend(["--profile", p])
    started = time.perf_counter()
    proc = subprocess.run(
        base + cmd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
        check=False,
    )
    return {
        "ok": proc.returncode == 0,
        "elapsed_ms": round((time.perf_counter() - started) * 1000, 1),
        "output": (proc.stdout or proc.stderr or "").strip()[-3000:],
    }


def docker_stats_snapshot() -> List[Dict[str, Any]]:
    proc = subprocess.run(
        ["docker", "stats", "--no-stream", "--format", "{{json .}}"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=30,
        check=False,
    )
    if proc.returncode != 0:
        return [{"error": (proc.stderr or proc.stdout or "").strip()}]
    rows: List[Dict[str, Any]] = []
    for line in (proc.stdout or "").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            rows.append(json.loads(line))
        except json.JSONDecodeError:
            rows.append({"raw": line})
    return rows


def run_host_adb_probe(*, adb_host: str = "127.0.0.1", adb_port: int = 5037) -> Dict[str, Any]:
    started = time.perf_counter()
    proc = subprocess.run(
        ["adb", "-H", adb_host, "-P", str(adb_port), "devices"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=30,
        check=False,
    )
    out = (proc.stdout or "") + (proc.stderr or "")
    device_lines = [
        ln for ln in out.splitlines() if "\tdevice" in ln and not ln.strip().startswith("List")
    ]
    return {
        "adb_probe_ok": proc.returncode == 0,
        "adb_probe_ms": round((time.perf_counter() - started) * 1000, 1),
        "adb_device_count": len(device_lines),
        "adb_probe_output": out.strip()[-2000:],
    }


def run_appium_status_probe(*, host: str, port: int, timeout_sec: float = 5.0) -> Dict[str, Any]:
    url = f"http://{host}:{port}/status"
    started = time.perf_counter()
    try:
        with urllib.request.urlopen(url, timeout=timeout_sec) as resp:
            body = resp.read().decode("utf-8", errors="replace")
        elapsed = round((time.perf_counter() - started) * 1000, 1)
        ok = '"ready":true' in body.replace(" ", "").lower() or resp.status == 200
        return {
            "appium_probe_ok": ok,
            "appium_probe_ms": elapsed,
            "appium_status_body": body[:500],
        }
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        return {
            "appium_probe_ok": False,
            "appium_probe_ms": round((time.perf_counter() - started) * 1000, 1),
            "appium_probe_error": str(exc)[:300],
        }


def run_scheme_measurement(
    *,
    deploy_fn,
    probe_fn,
    sample_interval: float,
    settle_sec: float = 3.0,
) -> Dict[str, Any]:
    """部署 → 等待稳定 → 探测 → docker stats + 宿主机采样。"""
    level: Dict[str, Any] = {}
    sampler = HostResourceSampler(interval_sec=sample_interval)
    with measure_host_resources() as host:
        sampler.start()
        deploy = deploy_fn()
        level.update(deploy)
        if deploy.get("deploy_ok", True):
            if settle_sec > 0:
                time.sleep(settle_sec)
            probe = probe_fn()
            level.update(probe)
            level["docker_stats"] = docker_stats_snapshot()
        during = sampler.stop()
    level.update(merge_resource_payload(host, during=during))
    level["probe_ok"] = bool(
        level.get("adb_probe_ok")
        or level.get("appium_probe_ok")
        or (level.get("redis_probe_ok") and level.get("adb_probe_ok") is not False)
    )
    return level


def worker_container_adb_probe(
    compose_path: Path,
    *,
    profiles: Optional[Sequence[str]] = None,
) -> Dict[str, Any]:
    return compose_run_probe(
        compose_path,
        "worker",
        ["python", "-m", "startup_verify.benchmark.worker_probe"],
        profiles=profiles,
    )


def redis_container_ping_probe(
    compose_path: Path,
    *,
    profiles: Optional[Sequence[str]] = None,
) -> Dict[str, Any]:
    result = compose_run_probe(
        compose_path,
        "redis",
        ["redis-cli", "ping"],
        profiles=profiles,
        timeout=30,
    )
    return {
        "redis_probe_ok": result.get("ok"),
        "redis_probe_ms": result.get("elapsed_ms"),
        "redis_probe_output": result.get("output"),
    }
