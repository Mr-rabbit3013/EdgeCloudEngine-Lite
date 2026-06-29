# -*- coding: utf-8 -*-
from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List

_BENCHMARK_DIR = Path(__file__).resolve().parent
_MODULE_DIR = _BENCHMARK_DIR.parent
DEFAULT_BENCHMARK_CONFIG = _MODULE_DIR / "benchmark_config.json"


@dataclass
class ExperimentFlags:
    e0_adb_connect: bool = True
    e0_dry_run_repeat: int = 5
    e1_screencap_rounds: int = 10
    e1_screencap_concurrency_levels: List[int] = field(default_factory=lambda: [1, 2, 4])
    e1_ocr_concurrency_levels: List[int] = field(default_factory=lambda: [1, 2, 4])
    e1_ocr_concurrency_enabled: bool = False
    e1_dry_run_repeat: int = 5
    e1_appium_warmup: bool = False
    e1_appium_warmup_timeout_sec: int = 45
    e1_execute_plan: bool = False
    e1_execute_plan_device_limit: int = 0
    e1_execute_plan_timeout_sec: int = 300
    e1_execute_plan_short_timeouts: bool = True
    e1_execute_plan_lite_rpa: bool = True
    e1_use_adb_online_devices: bool = True


@dataclass
class DockerWorkerConfig:
    enabled: bool = False
    compose_file: str = "startup_verify/docker/docker-compose.worker.yml"
    adb_host: str = "host.docker.internal"
    adb_port: int = 5037
    replica_levels: List[int] = field(default_factory=lambda: [1, 2, 4])


@dataclass
class ResourceLimitsConfig:
    min_memory_available_gb: float = 2.0
    max_memory_percent: float = 90.0
    max_cpu_percent_sustained: float = 85.0
    host_sample_interval_sec: float = 0.25


@dataclass
class BenchmarkConfig:
    path: Path
    research_scope: Dict[str, Any]
    verify_config_path: Path
    output_dir: Path
    adb_connect_on_start: bool
    experiments: ExperimentFlags
    docker_worker: DockerWorkerConfig
    resource_limits: ResourceLimitsConfig
    raw: Dict[str, Any]


def _resolve_benchmark_path(path: str | Path | None) -> Path:
    if path:
        return Path(path).expanduser().resolve()
    env = os.environ.get("DEVICE_SCALE_LAB_CONFIG", "").strip()
    if env:
        return Path(env).expanduser().resolve()
    return DEFAULT_BENCHMARK_CONFIG


def scale_fold_count(cfg_raw: Dict[str, Any] | None = None) -> int:
    lab = (cfg_raw or {}).get("device_scale_lab") or {}
    return max(1, int(lab.get("scale_fold_count") or 5))


def load_benchmark_config(path: str | Path | None = None) -> BenchmarkConfig:
    cfg_path = _resolve_benchmark_path(path)
    raw = json.loads(cfg_path.read_text(encoding="utf-8"))
    scope = dict(raw.get("research_scope") or {})
    verify_ref = str(raw.get("verify_config_path") or "").strip()
    if verify_ref:
        verify_path = Path(verify_ref).expanduser().resolve()
    else:
        verify_path = _MODULE_DIR / "verify_config.json"

    out_ref = str(raw.get("output_dir") or "tests/device_scale_lab").strip()
    out_path = Path(out_ref)
    if not out_path.is_absolute():
        out_path = (_MODULE_DIR.parent / out_ref).resolve()

    exp_raw = raw.get("experiments") or {}
    experiments = ExperimentFlags(
        e0_adb_connect=bool(exp_raw.get("e0_adb_connect", True)),
        e0_dry_run_repeat=int(exp_raw.get("e0_dry_run_repeat", 5)),
        e1_screencap_rounds=int(exp_raw.get("e1_screencap_rounds", 10)),
        e1_screencap_concurrency_levels=[
            int(x) for x in (exp_raw.get("e1_screencap_concurrency_levels") or [1, 2, 4])
        ],
        e1_ocr_concurrency_levels=[
            int(x) for x in (exp_raw.get("e1_ocr_concurrency_levels") or [1, 2, 4])
        ],
        e1_ocr_concurrency_enabled=bool(exp_raw.get("e1_ocr_concurrency_enabled", True)),
        e1_dry_run_repeat=int(exp_raw.get("e1_dry_run_repeat", 5)),
        e1_appium_warmup=bool(exp_raw.get("e1_appium_warmup", False)),
        e1_appium_warmup_timeout_sec=int(exp_raw.get("e1_appium_warmup_timeout_sec", 45)),
        e1_execute_plan=bool(exp_raw.get("e1_execute_plan", False)),
        e1_execute_plan_device_limit=int(exp_raw.get("e1_execute_plan_device_limit", 0)),
        e1_execute_plan_timeout_sec=int(exp_raw.get("e1_execute_plan_timeout_sec", 300)),
        e1_execute_plan_short_timeouts=bool(exp_raw.get("e1_execute_plan_short_timeouts", True)),
        e1_execute_plan_lite_rpa=bool(exp_raw.get("e1_execute_plan_lite_rpa", True)),
        e1_use_adb_online_devices=bool(exp_raw.get("e1_use_adb_online_devices", True)),
    )
    docker_raw = raw.get("docker_worker") or {}
    docker_worker = DockerWorkerConfig(
        enabled=bool(docker_raw.get("enabled", False)),
        compose_file=str(docker_raw.get("compose_file") or "startup_verify/docker/docker-compose.worker.yml"),
        adb_host=str(docker_raw.get("adb_host") or "host.docker.internal"),
        adb_port=int(docker_raw.get("adb_port", 5037)),
        replica_levels=[int(x) for x in (docker_raw.get("replica_levels") or [1, 2, 4])],
    )
    limits_raw = raw.get("resource_limits") or {}
    resource_limits = ResourceLimitsConfig(
        min_memory_available_gb=float(limits_raw.get("min_memory_available_gb", 2.0)),
        max_memory_percent=float(limits_raw.get("max_memory_percent", 90.0)),
        max_cpu_percent_sustained=float(limits_raw.get("max_cpu_percent_sustained", 85.0)),
        host_sample_interval_sec=float(limits_raw.get("host_sample_interval_sec", 0.25)),
    )
    return BenchmarkConfig(
        path=cfg_path,
        research_scope=scope,
        verify_config_path=verify_path,
        output_dir=out_path,
        adb_connect_on_start=bool(raw.get("adb_connect_on_start", True)),
        experiments=experiments,
        docker_worker=docker_worker,
        resource_limits=resource_limits,
        raw=raw,
    )
