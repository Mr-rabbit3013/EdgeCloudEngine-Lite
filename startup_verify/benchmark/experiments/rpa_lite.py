# -*- coding: utf-8 -*-
"""实验专用精简 RPA：仅打开同城游大厅，不进入搜索/选模式。不修改 startup_verify 验证流程。"""
from __future__ import annotations

import logging
import traceback
from concurrent.futures import ProcessPoolExecutor, as_completed
from dataclasses import dataclass
from typing import Any, Dict, List

from startup_verify.rpa.appium_bootstrap import bootstrap_appium_session, ensure_desktop_sdk_on_path
from startup_verify.rpa.screen_state import is_game_activity
from startup_verify.verify_config import VerifyConfig, load_verify_config

logger = logging.getLogger(__name__)


@dataclass
class LiteRpaJob:
    device_id: str
    label: str
    system_port: int
    appium_port: int
    appium_host: str
    app_package: str
    app_activity: str
    app_launch_wait_sec: float
    app_launch_retries: int
    appium_auto_start_server: bool


def _run_lite_job(job: LiteRpaJob) -> Dict[str, Any]:
    report: Dict[str, Any] = {
        "device_id": job.device_id,
        "label": job.label,
        "ok": False,
        "flow": "lite_open_tongcheng_only",
        "error": "",
        "activity": "",
    }
    ensure_desktop_sdk_on_path()
    try:
        bootstrap_appium_session(
            host=job.appium_host,
            port=job.appium_port,
            device_id=job.device_id,
            system_port=job.system_port,
            app_package=job.app_package,
            app_activity=job.app_activity,
            auto_start_server=job.appium_auto_start_server,
        )
        from startup_verify.rpa.tongcheng_flow import open_tongcheng_app

        open_tongcheng_app(
            job.app_package,
            job.app_activity,
            job.app_launch_wait_sec,
            max_retries=job.app_launch_retries,
            device_label=job.label,
            device_id=job.device_id,
        )
        from auto_engine_client.api.appium.automator import get_page

        activity = get_page() or ""
        report["activity"] = activity
        report["ok"] = is_game_activity(activity, job.app_package)
        if not report["ok"]:
            report["error"] = f"activity not in gamecenter: {activity or '(empty)'}"
    except Exception as exc:
        report["error"] = str(exc)
        report["traceback"] = traceback.format_exc()
        logger.exception("[benchmark-lite] device=%s failed", job.device_id)
    finally:
        try:
            from auto_engine_client.api.appium.automator import stop_webdriver

            stop_webdriver()
        except Exception:
            pass
    return report


def _build_jobs(verify_cfg: VerifyConfig, *, device_limit: int) -> List[LiteRpaJob]:
    devices = list(verify_cfg.devices)
    if device_limit > 0:
        devices = devices[:device_limit]
    shared_port = devices[0].appium_port if devices else 4723
    jobs: List[LiteRpaJob] = []
    for dev in devices:
        port = dev.appium_port if verify_cfg.rpa.dual_appium_server else shared_port
        jobs.append(
            LiteRpaJob(
                device_id=dev.device_id,
                label=dev.label or dev.device_id,
                system_port=dev.system_port,
                appium_port=port,
                appium_host=verify_cfg.rpa.appium_host,
                app_package=verify_cfg.app.package,
                app_activity=verify_cfg.app.activity,
                app_launch_wait_sec=verify_cfg.rpa.app_launch_wait_sec,
                app_launch_retries=verify_cfg.rpa.app_launch_retries,
                appium_auto_start_server=verify_cfg.rpa.appium_auto_start_server,
            )
        )
    return jobs


def run_benchmark_lite_rpa(verify_config_path: str, *, device_limit: int = 0) -> Dict[str, Any]:
    """并行在各设备上仅打开同城游，返回与 execute_plan 类似的结构供 E1-1 写入报告。"""
    verify_cfg = load_verify_config(verify_config_path)
    jobs = _build_jobs(verify_cfg, device_limit=device_limit)
    if not jobs:
        return {"ok": False, "dry_run": False, "reports": [], "error": "no devices configured"}

    max_workers = min(len(jobs), max(1, verify_cfg.rpa.max_workers))
    logger.info("[benchmark-lite] 并行打开同城游 %d 台 worker=%d", len(jobs), max_workers)

    reports: List[Dict[str, Any]] = []
    if max_workers <= 1:
        reports = [_run_lite_job(job) for job in jobs]
    else:
        with ProcessPoolExecutor(max_workers=max_workers) as pool:
            future_map = {pool.submit(_run_lite_job, job): job for job in jobs}
            for future in as_completed(future_map):
                job = future_map[future]
                try:
                    reports.append(future.result())
                except Exception as exc:
                    reports.append(
                        {
                            "device_id": job.device_id,
                            "label": job.label,
                            "ok": False,
                            "flow": "lite_open_tongcheng_only",
                            "error": str(exc),
                        }
                    )

    ok = all(item.get("ok") for item in reports)
    return {
        "ok": ok,
        "dry_run": False,
        "flow": "lite_open_tongcheng_only",
        "reports": reports,
    }
