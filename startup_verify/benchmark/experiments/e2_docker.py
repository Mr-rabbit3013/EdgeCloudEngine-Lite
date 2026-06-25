# -*- coding: utf-8 -*-
"""E2：本机 Windows 各容器方案对比实验（MuMu 在宿主机，容器为编排层）。"""
from __future__ import annotations

import logging
import time
from typing import Any, Dict, List

from startup_verify.benchmark.config import BenchmarkConfig
from startup_verify.benchmark.experiments.docker_util import (
    compose_config_ok,
    compose_down,
    compose_up,
    docker_daemon_ok,
    redis_container_ping_probe,
    resolve_compose_path,
    run_appium_status_probe,
    run_host_adb_probe,
    run_scheme_measurement,
    worker_container_adb_probe,
)

logger = logging.getLogger(__name__)

DEFAULT_SCHEMES = [
    "host_baseline",
    "worker_x1",
    "worker_x2",
    "worker_x4",
    "worker_redis",
    "appium_container",
    "stack_worker_appium",
    "stack_full",
]


def _scheme_catalog(appium_port: int) -> Dict[str, Dict[str, Any]]:
    return {
        "host_baseline": {
            "label_zh": "A0 宿主机直连 ADB（无容器）",
            "containers_zh": "0",
            "services": [],
        },
        "worker_x1": {
            "label_zh": "A1 Worker×1",
            "containers_zh": "1×Worker",
            "services": ["worker"],
            "scale": {"worker": 1},
        },
        "worker_x2": {
            "label_zh": "A2 Worker×2",
            "containers_zh": "2×Worker",
            "services": ["worker"],
            "scale": {"worker": 2},
        },
        "worker_x4": {
            "label_zh": "A3 Worker×4",
            "containers_zh": "4×Worker",
            "services": ["worker"],
            "scale": {"worker": 4},
        },
        "worker_redis": {
            "label_zh": "B1 Worker×1 + Redis",
            "containers_zh": "1×Worker + Redis",
            "services": ["worker", "redis"],
            "scale": {"worker": 1},
            "profiles": ["queue"],
        },
        "appium_container": {
            "label_zh": "B2 Appium 容器",
            "containers_zh": "1×Appium",
            "services": ["appium"],
            "appium_probe_port": appium_port,
        },
        "stack_worker_appium": {
            "label_zh": "C1 Worker×1 + Appium",
            "containers_zh": "1×Worker + 1×Appium",
            "services": ["worker", "appium"],
            "scale": {"worker": 1},
            "appium_probe_port": appium_port,
        },
        "stack_full": {
            "label_zh": "C2 Worker×1 + Appium + Redis",
            "containers_zh": "1×Worker + 1×Appium + Redis",
            "services": ["worker", "appium", "redis"],
            "scale": {"worker": 1},
            "profiles": ["queue"],
            "appium_probe_port": appium_port,
        },
    }


def _docker_mem_summary(stats: List[Dict[str, Any]]) -> Optional[float]:
    total_mb = 0.0
    found = False
    for row in stats:
        if not isinstance(row, dict) or row.get("error") or row.get("raw"):
            continue
        mem = str(row.get("MemUsage") or "")
        if "/" not in mem:
            continue
        used_part = mem.split("/", 1)[0].strip()
        found = True
        if used_part.endswith("GiB"):
            total_mb += float(used_part[:-3].strip()) * 1024
        elif used_part.endswith("MiB"):
            total_mb += float(used_part[:-3].strip())
        elif used_part.endswith("KiB"):
            total_mb += float(used_part[:-3].strip()) / 1024
    if not found:
        return None
    return round(total_mb / 1024, 3)


def _run_host_baseline_scheme(
    *,
    adb_host: str,
    adb_port: int,
    appium_host: str,
    appium_port: int,
    sample_interval: float,
    cooldown_sec: float,
) -> Dict[str, Any]:
    if cooldown_sec > 0:
        time.sleep(cooldown_sec)

    def deploy_fn() -> Dict[str, Any]:
        return {"deploy_ok": True, "deploy_ms": 0.0, "deploy_output": "no container"}

    def probe_fn() -> Dict[str, Any]:
        adb = run_host_adb_probe(adb_host=adb_host, adb_port=adb_port)
        appium = run_appium_status_probe(host=appium_host, port=4723)
        return {
            **adb,
            **appium,
            "adb_probe_ok": adb.get("adb_probe_ok"),
            "appium_probe_ok": appium.get("appium_probe_ok"),
        }

    level = run_scheme_measurement(
        deploy_fn=deploy_fn,
        probe_fn=probe_fn,
        sample_interval=sample_interval,
        settle_sec=0,
    )
    level["docker_stats"] = []
    level["docker_memory_gb_estimated"] = 0.0
    level["probe_ok"] = bool(level.get("adb_probe_ok"))
    return level


def _run_compose_scheme(
    *,
    compose_path,
    meta: Dict[str, Any],
    sample_interval: float,
    cooldown_sec: float,
    appium_host: str,
) -> Dict[str, Any]:
    profiles = meta.get("profiles") or []
    services = meta.get("services") or []
    scale = meta.get("scale") or {}
    appium_port = int(meta.get("appium_probe_port") or 4724)
    need_worker = bool(scale.get("worker")) or "worker" in services

    if cooldown_sec > 0:
        time.sleep(cooldown_sec)
    compose_down(compose_path, profiles=profiles)

    def deploy_fn() -> Dict[str, Any]:
        return compose_up(
            compose_path,
            services=services if services else None,
            scale=scale if scale else None,
            profiles=profiles if profiles else None,
        )

    def probe_fn() -> Dict[str, Any]:
        out: Dict[str, Any] = {}
        if need_worker:
            wp = worker_container_adb_probe(compose_path, profiles=profiles if profiles else None)
            out["adb_probe_ok"] = wp.get("ok")
            out["adb_probe_ms"] = wp.get("elapsed_ms")
            out["adb_probe_output"] = wp.get("output")
        if "redis" in services:
            rp = redis_container_ping_probe(compose_path, profiles=profiles if profiles else None)
            out.update(rp)
        if "appium" in services:
            ap = run_appium_status_probe(host=appium_host, port=appium_port, timeout_sec=15.0)
            out.update(ap)
            if not need_worker:
                host_adb = run_host_adb_probe()
                out["host_adb_device_count"] = host_adb.get("adb_device_count")
                out["adb_probe_ok"] = host_adb.get("adb_probe_ok")
        return out

    level = run_scheme_measurement(
        deploy_fn=deploy_fn,
        probe_fn=probe_fn,
        sample_interval=sample_interval,
        settle_sec=8.0 if "appium" in services else 3.0,
    )
    stats = level.get("docker_stats") or []
    level["docker_memory_gb_estimated"] = _docker_mem_summary(stats)
    level["container_count"] = len([s for s in stats if isinstance(s, dict) and s.get("Name")])
    ok_adb = level.get("adb_probe_ok") if need_worker or "appium" in services else True
    ok_redis = level.get("redis_probe_ok") if "redis" in services else True
    ok_appium = level.get("appium_probe_ok") if "appium" in services else True
    level["probe_ok"] = bool(ok_adb and ok_redis and ok_appium)
    return level


def run_docker_worker_check(cfg: BenchmarkConfig) -> Dict[str, Any]:
    raw = cfg.raw.get("container_experiments") or {}
    dw = cfg.docker_worker
    enabled = bool(raw.get("enabled", dw.enabled))
    compose_ref = str(raw.get("compose_file") or dw.compose_file or "startup_verify/docker/docker-compose.lab.yml")
    compose_path = resolve_compose_path(compose_ref)
    if not compose_path.name.endswith("lab.yml"):
        lab = resolve_compose_path("startup_verify/docker/docker-compose.lab.yml")
        if lab.is_file():
            compose_path = lab

    adb_host = str(raw.get("adb_host") or dw.adb_host or "host.docker.internal")
    adb_port = int(raw.get("adb_port") or dw.adb_port or 5037)
    appium_host = str(raw.get("appium_probe_host") or "127.0.0.1")
    appium_port = int(raw.get("appium_container_port") or 4724)
    scheme_ids = [str(x) for x in (raw.get("schemes") or DEFAULT_SCHEMES)]
    cooldown = float(raw.get("cooldown_between_schemes_sec") or 5.0)
    sample_interval = cfg.resource_limits.host_sample_interval_sec
    catalog = _scheme_catalog(appium_port)

    result: Dict[str, Any] = {
        "id": "E2-docker",
        "name": "windows_container_scheme_matrix",
        "enabled": enabled,
        "platform": "windows",
        "compose_file": str(compose_path),
        "adb_target": f"{adb_host}:{adb_port}",
        "appium_container_port": appium_port,
        "schemes_planned": scheme_ids,
        "scheme_results": [],
        "scale_levels": [],
        "notes_zh": "全部在本机 Windows；Android 在 MuMu 宿主机，容器仅 Worker/Appium/Redis 编排层",
    }

    if not enabled:
        result["skipped"] = True
        result["reason"] = "container_experiments.enabled=false"
        return result

    daemon_ok, daemon_err = docker_daemon_ok()
    result["docker_daemon_ok"] = daemon_ok
    if not daemon_ok:
        result["skipped"] = True
        result["reason"] = "docker daemon not running"
        result["docker_daemon_error"] = daemon_err
        result["recommendation_zh"] = "请启动 Docker Desktop 后执行: python -m startup_verify.benchmark --phase e2"
        return result

    ok_cfg, cfg_err = compose_config_ok(compose_path, profiles=["queue"])
    result["compose_config_ok"] = ok_cfg
    if not ok_cfg:
        result["skipped"] = True
        result["reason"] = "docker compose config failed"
        result["error"] = cfg_err
        return result

    scheme_results: List[Dict[str, Any]] = []
    for scheme_id in scheme_ids:
        meta = dict(catalog.get(scheme_id) or {})
        if not meta:
            scheme_results.append(
                {
                    "scheme_id": scheme_id,
                    "skipped": True,
                    "reason": "unknown scheme_id",
                }
            )
            continue
        meta["scheme_id"] = scheme_id
        logger.info("[E2] scheme=%s %s", scheme_id, meta.get("label_zh"))
        try:
            if scheme_id == "host_baseline":
                level = _run_host_baseline_scheme(
                    adb_host="127.0.0.1",
                    adb_port=5037,
                    appium_host=appium_host,
                    appium_port=4723,
                    sample_interval=sample_interval,
                    cooldown_sec=cooldown if scheme_results else 0,
                )
            else:
                level = _run_compose_scheme(
                    compose_path=compose_path,
                    meta=meta,
                    sample_interval=sample_interval,
                    cooldown_sec=cooldown if scheme_results else 0,
                    appium_host=appium_host,
                )
            level["scheme_id"] = scheme_id
            level["label_zh"] = meta.get("label_zh")
            level["containers_zh"] = meta.get("containers_zh")
            scheme_results.append(level)
            logger.info(
                "[E2] %s probe_ok=%s host_mem_delta=%s docker_mem=%s",
                scheme_id,
                level.get("probe_ok"),
                (level.get("host_delta") or {}).get("memory_used_gb_delta"),
                level.get("docker_memory_gb_estimated"),
            )
        except Exception as exc:
            scheme_results.append(
                {
                    "scheme_id": scheme_id,
                    "label_zh": meta.get("label_zh"),
                    "skipped": True,
                    "reason": str(exc)[:300],
                }
            )
        finally:
            compose_down(compose_path, profiles=["queue"])

    result["scheme_results"] = scheme_results
    result["probe_ok"] = all(item.get("probe_ok") for item in scheme_results if not item.get("skipped"))
    legacy_levels = []
    for item in scheme_results:
        if item.get("scheme_id", "").startswith("worker_x") and not item.get("skipped"):
            replicas = (catalog.get(item["scheme_id"]) or {}).get("scale", {}).get("worker")
            legacy_levels.append(
                {
                    "replicas": replicas,
                    "probe_ok": item.get("probe_ok"),
                    "deploy_ok": item.get("deploy_ok"),
                    "host_during": item.get("host_during"),
                    "host_delta": item.get("host_delta"),
                    "docker_stats": item.get("docker_stats"),
                    "scheme_id": item.get("scheme_id"),
                }
            )
    result["scale_levels"] = legacy_levels
    return result
