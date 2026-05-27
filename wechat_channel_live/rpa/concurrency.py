# -*- coding: utf-8 -*-
"""多设备 RPA 并发调度（子进程隔离 Appium session）。"""

from __future__ import annotations

import logging
from concurrent.futures import ProcessPoolExecutor, as_completed
from typing import List

from wechat_channel_live.rpa.appium_bootstrap import ensure_desktop_sdk_on_path
from wechat_channel_live.rpa.device_runner import DeviceRpaJob, run_device_rpa_job
from wechat_channel_live.scheduling_config import RpaConcurrencyConfig, SchedulingConfig

logger = logging.getLogger(__name__)


def _resolve_worker_count(job_count: int, rpa_cfg: RpaConcurrencyConfig) -> int:
    if job_count <= 0:
        return 0
    if rpa_cfg.max_concurrent_devices > 0:
        return min(job_count, rpa_cfg.max_concurrent_devices)
    return job_count


def _prepare_shared_appium_server(job: DeviceRpaJob) -> None:
    """并发子进程启动前，由主进程先拉起并等待 Appium Server（避免多进程争抢）。"""
    ensure_desktop_sdk_on_path()
    from wechat_channel_live.rpa.appium_bootstrap import load_sdk_env
    from auto_engine_client.drivers.appium_impl import ensure_appium_environment

    load_sdk_env()
    host = job.appium_host or "127.0.0.1"
    port = job.appium_port if job.appium_port is not None else 4723
    logger.info("[调度决策][RPA] 主进程预启动 Appium %s:%s（并发模式）", host, port)
    ensure_appium_environment(
        host=host,
        port=port,
        auto_start_server=True,
        check_plugin=False,
        wait_seconds=10.0,
    )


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

    jobs_with_work = [j for j in jobs if j.assignments]
    jobs_empty = [j for j in jobs if not j.assignments]
    reports_by_device: dict[str, dict] = {}

    for job in jobs_empty:
        reports_by_device[job.device_id] = run_device_rpa_job(job)

    if not jobs_with_work:
        if jobs_empty:
            logger.info(
                "[调度决策][RPA] 本轮无分配任务，%d 台设备（已检查到期退场）",
                len(jobs),
            )
        return [reports_by_device[j.device_id] for j in jobs]

    if len(jobs_with_work) == 1:
        job = jobs_with_work[0]
        reports_by_device[job.device_id] = run_device_rpa_job(job)
        return [reports_by_device[j.device_id] for j in jobs]

    _prepare_shared_appium_server(jobs_with_work[0])
    for job in jobs_with_work:
        job.appium_auto_start_server = False

    workers = _resolve_worker_count(len(jobs_with_work), rpa_cfg)
    logger.info(
        "[调度决策][RPA] 并发执行 %d 台设备（有任务 %d），worker=%d，stagger≥%.1fs",
        len(jobs),
        len(jobs_with_work),
        workers,
        max(rpa_cfg.device_startup_stagger_sec, rpa_cfg.concurrent_min_stagger_sec),
    )

    with ProcessPoolExecutor(max_workers=workers) as pool:
        future_map = {pool.submit(run_device_rpa_job, job): job for job in jobs_with_work}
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

    return [reports_by_device[j.device_id] for j in jobs]


def run_devices_for_cycle(
    cfg: SchedulingConfig,
    jobs: List[DeviceRpaJob],
    rpa_cfg: RpaConcurrencyConfig,
) -> List[dict]:
    """对一轮调度生成的设备任务执行 RPA。"""
    enabled_jobs = [j for j in jobs if j.device_id]
    return run_device_jobs(enabled_jobs, rpa_cfg)
