from __future__ import annotations

import logging
from concurrent.futures import ProcessPoolExecutor, as_completed
from typing import Any, Dict, List

from startup_verify.rpa.appium_bootstrap import ensure_desktop_sdk_on_path, warmup_appium_session
from startup_verify.rpa.device_runner import DeviceVerifyJob, run_device_verify_job
from startup_verify.verify_config import RpaConfig, VerifyConfig

logger = logging.getLogger(__name__)


def _resolve_worker_count(jobs: List[DeviceVerifyJob], rpa_cfg: RpaConfig) -> int:
    if not jobs:
        return 0
    return min(len(jobs), max(1, rpa_cfg.max_workers))


def _shared_appium_port(cfg: VerifyConfig) -> int:
    return cfg.devices[0].appium_port if cfg.devices else 4723


def _prepare_appium_for_execute(cfg: VerifyConfig) -> None:
    """Execute 前预热 Appium：单 Server 模式共用同一端口，多 Server 模式每设备独立端口。"""
    if not cfg.devices:
        return
    ensure_desktop_sdk_on_path()
    if cfg.rpa.dual_appium_server:
        logger.info("[RPA] 多 Appium Server 模式（每设备独立端口）")
    else:
        port = _shared_appium_port(cfg)
        logger.info(
            "[RPA] 单 Appium Server 模式，共用 %s:%s（systemPort 仍按设备区分）",
            cfg.rpa.appium_host,
            port,
        )
    for device in cfg.devices:
        port = device.appium_port if cfg.rpa.dual_appium_server else _shared_appium_port(cfg)
        try:
            warmup_appium_session(
                host=cfg.rpa.appium_host,
                port=port,
                device_id=device.device_id,
                system_port=device.system_port,
                app_package=cfg.app.package,
                app_activity=cfg.app.activity,
                auto_start_server=cfg.rpa.appium_auto_start_server,
            )
        except Exception as exc:
            logger.warning(
                "[RPA] Appium warmup skipped device=%s port=%s err=%s",
                device.device_id,
                port,
                exc,
            )


def run_device_jobs(jobs: List[DeviceVerifyJob], rpa_cfg: RpaConfig) -> List[Dict[str, Any]]:
    if not jobs:
        return []
    worker_count = _resolve_worker_count(jobs, rpa_cfg)
    logger.info("[RPA] 并行执行 %d 台设备，worker=%d", len(jobs), worker_count)

    if worker_count <= 1:
        return [run_device_verify_job(job) for job in jobs]

    reports: List[Dict[str, Any]] = []
    with ProcessPoolExecutor(max_workers=worker_count) as pool:
        future_map = {pool.submit(run_device_verify_job, job): job for job in jobs}
        for future in as_completed(future_map):
            job = future_map[future]
            try:
                reports.append(future.result())
            except Exception as exc:
                logger.exception("[RPA] 设备 %s 子进程失败", job.device_id)
                reports.append(
                    {
                        "device_id": job.device_id,
                        "label": job.label,
                        "ok": False,
                        "error": str(exc),
                    }
                )
    return reports


def run_devices_for_cycle(cfg: VerifyConfig, jobs: List[DeviceVerifyJob]) -> List[Dict[str, Any]]:
    if jobs and jobs[0].execute:
        _prepare_appium_for_execute(cfg)
    return run_device_jobs(jobs, cfg.rpa)


# 兼容旧引用
_prepare_shared_appium_server = _prepare_appium_for_execute
