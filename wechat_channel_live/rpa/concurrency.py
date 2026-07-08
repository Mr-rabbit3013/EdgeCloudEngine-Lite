# -*- coding: utf-8 -*-
"""多设备 RPA 并发调度（子进程隔离 Appium session）。"""

from __future__ import annotations

import logging
import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from typing import List, Set, Tuple

from wechat_channel_live.rpa.appium_bootstrap import ensure_desktop_sdk_on_path, warmup_appium_session
from wechat_channel_live.rpa.device_runner import DeviceRpaJob, run_device_rpa_job
from wechat_channel_live.scheduling_config import (
    RpaConcurrencyConfig,
    SchedulingConfig,
    build_wechat_live_ui,
    find_device,
    load_scheduling_config,
    merge_appium_extra_caps,
)

logger = logging.getLogger(__name__)


def _resolve_worker_count(job_count: int, rpa_cfg: RpaConcurrencyConfig) -> int:
    if job_count <= 0:
        return 0
    if rpa_cfg.max_concurrent_devices > 0:
        return min(job_count, rpa_cfg.max_concurrent_devices)
    return job_count


def _job_appium_endpoint(job: DeviceRpaJob) -> Tuple[str, int]:
    host = (job.appium_host or "").strip() or "127.0.0.1"
    port = int(job.appium_port if job.appium_port is not None else 4723)
    return host, port


def _prepare_appium_servers_for_jobs(
    jobs: List[DeviceRpaJob],
    *,
    wait_seconds: float = 10.0,
) -> None:
    """方案 D：为每台设备涉及的 Appium Server 端口分别预启动（双 Server / 多端口）。"""
    ensure_desktop_sdk_on_path()
    from wechat_channel_live.rpa.appium_bootstrap import load_sdk_env
    from auto_engine_client.drivers.appium_impl import ensure_appium_environment

    load_sdk_env()
    endpoints: Set[Tuple[str, int]] = set()
    for job in jobs:
        endpoints.add(_job_appium_endpoint(job))

    for host, port in sorted(endpoints):
        logger.info("[调度决策][RPA] 预启动 Appium Server %s:%s", host, port)
        ensure_appium_environment(
            host=host,
            port=port,
            auto_start_server=True,
            check_plugin=False,
            wait_seconds=wait_seconds,
        )


def _serial_session_bootstrap(
    jobs: List[DeviceRpaJob],
    cfg: SchedulingConfig,
    rpa_cfg: RpaConcurrencyConfig,
) -> None:
    """方案 D：主进程串行预建各设备 Appium 会话（安装 Settings 后 quit），再进入并发 RPA。"""
    jobs_with_work = [j for j in jobs if j.assignments]
    if not jobs_with_work:
        return

    logger.info(
        "[调度决策][RPA] 串行会话预热 共 %d 台（间隔 %.1fs）",
        len(jobs_with_work),
        rpa_cfg.session_bootstrap_interval_sec,
    )
    for index, job in enumerate(jobs_with_work):
        if index > 0 and rpa_cfg.session_bootstrap_interval_sec > 0:
            time.sleep(rpa_cfg.session_bootstrap_interval_sec)
        device_cfg = find_device(cfg, job.device_id)
        if device_cfg is None:
            from wechat_channel_live.scheduling_config import DeviceConfig

            device_cfg = DeviceConfig(device_id=job.device_id, account_ids=list(job.account_ids))
        ui = build_wechat_live_ui(cfg, device_cfg)
        host, port = _job_appium_endpoint(job)
        try:
            warmup_appium_session(
                ui,
                host=host,
                port=port,
                device=job.device_id,
                system_port=job.system_port,
                extra_caps=merge_appium_extra_caps(device_cfg, rpa_cfg),
                auto_start_server=False,
                wait_seconds=10,
            )
        except Exception:
            logger.exception(
                "[调度决策][RPA] 设备 %s 会话预热失败（后续子进程仍会重试建会话）",
                job.device_id,
            )


def run_device_jobs(
    jobs: List[DeviceRpaJob],
    rpa_cfg: RpaConcurrencyConfig,
    *,
    scheduling_cfg: SchedulingConfig | None = None,
) -> List[dict]:
    """按配置串行或并行执行设备 RPA 任务。"""
    if not jobs:
        return []

    cfg_path = jobs[0].config_path if jobs and jobs[0].config_path else None
    cfg = scheduling_cfg or load_scheduling_config(cfg_path)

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

    # 方案 D-1：各设备独立 Appium Server 端口
    _prepare_appium_servers_for_jobs(jobs_with_work, wait_seconds=10.0)

    # 方案 D-2：主进程串行预建会话（Settings / uiautomator2）
    if rpa_cfg.serial_session_bootstrap:
        _serial_session_bootstrap(jobs_with_work, cfg, rpa_cfg)

    for job in jobs_with_work:
        job.appium_auto_start_server = False

    workers = _resolve_worker_count(len(jobs_with_work), rpa_cfg)
    stagger = max(rpa_cfg.device_startup_stagger_sec, rpa_cfg.concurrent_min_stagger_sec)
    logger.info(
        "[调度决策][RPA] 并发执行 %d 台设备（有任务 %d），worker=%d，"
        "dual_appium=%s stagger≥%.1fs",
        len(jobs),
        len(jobs_with_work),
        workers,
        rpa_cfg.dual_appium_server,
        stagger,
    )
    for job in jobs_with_work:
        host, port = _job_appium_endpoint(job)
        logger.info(
            "[调度决策][RPA]   设备 %s → Appium %s:%s systemPort=%s",
            job.device_id,
            host,
            port,
            job.system_port,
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
    return run_device_jobs(enabled_jobs, rpa_cfg, scheduling_cfg=cfg)
