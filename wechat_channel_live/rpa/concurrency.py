# -*- coding: utf-8 -*-
"""多设备 RPA 并发调度（子进程隔离 Appium session）。"""

from __future__ import annotations

import logging
from concurrent.futures import ProcessPoolExecutor, as_completed
from typing import List

from wechat_channel_live.rpa.device_runner import DeviceRpaJob, run_device_rpa_job
from wechat_channel_live.scheduling_config import RpaConcurrencyConfig, SchedulingConfig

logger = logging.getLogger(__name__)


def _resolve_worker_count(job_count: int, rpa_cfg: RpaConcurrencyConfig) -> int:
    if job_count <= 0:
        return 0
    if rpa_cfg.max_concurrent_devices > 0:
        return min(job_count, rpa_cfg.max_concurrent_devices)
    return job_count


def run_device_jobs(
    jobs: List[DeviceRpaJob],
    rpa_cfg: RpaConcurrencyConfig,
) -> List[dict]:
    """按配置串行或并行执行设备 RPA 任务。"""
    if not jobs:
        return []

    if not rpa_cfg.concurrent_devices or len(jobs) == 1:
        reports: List[dict] = []
        for job in jobs:
            logger.info("[调度决策][RPA] 设备 %s（串行）", job.device_id)
            reports.append(run_device_rpa_job(job))
        return reports

    workers = _resolve_worker_count(len(jobs), rpa_cfg)
    logger.info(
        "[调度决策][RPA] 并发执行 %d 台设备，worker=%d，stagger=%.1fs",
        len(jobs),
        workers,
        rpa_cfg.device_startup_stagger_sec,
    )

    reports_by_device: dict[str, dict] = {}
    with ProcessPoolExecutor(max_workers=workers) as pool:
        future_map = {pool.submit(run_device_rpa_job, job): job for job in jobs}
        for future in as_completed(future_map):
            job = future_map[future]
            try:
                report = future.result()
            except Exception:
                logger.exception("[调度决策][RPA] 设备 %s 并发任务失败", job.device_id)
                report = {
                    "device_id": job.device_id,
                    "account_ids": job.account_ids,
                    "error": "device_rpa_job_failed",
                }
            reports_by_device[job.device_id] = report

    return [reports_by_device[j.device_id] for j in jobs if j.device_id in reports_by_device]


def run_devices_for_cycle(
    cfg: SchedulingConfig,
    jobs: List[DeviceRpaJob],
    rpa_cfg: RpaConcurrencyConfig,
) -> List[dict]:
    """对一轮调度生成的设备任务执行 RPA。"""
    enabled_jobs = [j for j in jobs if j.device_id]
    return run_device_jobs(enabled_jobs, rpa_cfg)
