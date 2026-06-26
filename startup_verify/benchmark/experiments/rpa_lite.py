# -*- coding: utf-8 -*-
"""实验专用 RPA：同城游搜索并打开游戏（至「开始玩」）；N 台在线设备并行各跑一遍。"""
from __future__ import annotations

import logging
import traceback
from concurrent.futures import ProcessPoolExecutor, as_completed
from dataclasses import dataclass
from typing import Any, Dict, List

from startup_verify.rpa.appium_bootstrap import bootstrap_appium_session, ensure_desktop_sdk_on_path
from startup_verify.verify_config import VerifyConfig, load_verify_config

logger = logging.getLogger(__name__)

FLOW_ID = "benchmark_search_and_open_game"
FLOW_NOTE_ZH = "同城游：打开 App → 搜索 → 选首条结果 → 点击「开始玩」（N 台设备并行各跑一遍）"


@dataclass
class LiteRpaJob:
    device_id: str
    label: str
    system_port: int
    appium_port: int
    appium_host: str
    app_package: str
    app_activity: str
    search_keyword: str
    game_match_text: str
    start_play_button_text: str
    app_launch_wait_sec: float
    app_launch_retries: int
    step_wait_sec: float
    search_result_wait_sec: float
    appium_auto_start_server: bool


def _run_lite_job(job: LiteRpaJob) -> Dict[str, Any]:
    report: Dict[str, Any] = {
        "device_id": job.device_id,
        "label": job.label,
        "ok": False,
        "flow": FLOW_ID,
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
        from startup_verify.rpa.tongcheng_flow import run_search_and_open_game

        activity = run_search_and_open_game(
            app_package=job.app_package,
            app_activity=job.app_activity,
            search_keyword=job.search_keyword,
            game_match_text=job.game_match_text,
            start_play_button_text=job.start_play_button_text,
            app_launch_wait_sec=job.app_launch_wait_sec,
            app_launch_retries=job.app_launch_retries,
            step_wait_sec=job.step_wait_sec,
            search_result_wait_sec=job.search_result_wait_sec,
            device_label=job.label,
            device_id=job.device_id,
        )
        report["activity"] = activity
        report["ok"] = True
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
    app = verify_cfg.app
    rpa = verify_cfg.rpa
    jobs: List[LiteRpaJob] = []
    for dev in devices:
        port = dev.appium_port if verify_cfg.rpa.dual_appium_server else shared_port
        jobs.append(
            LiteRpaJob(
                device_id=dev.device_id,
                label=dev.label or dev.device_id,
                system_port=dev.system_port,
                appium_port=port,
                appium_host=rpa.appium_host,
                app_package=app.package,
                app_activity=app.activity,
                search_keyword=app.search_keyword,
                game_match_text=app.game_match_text,
                start_play_button_text=app.start_play_button_text,
                app_launch_wait_sec=rpa.app_launch_wait_sec,
                app_launch_retries=rpa.app_launch_retries,
                step_wait_sec=rpa.step_wait_sec,
                search_result_wait_sec=rpa.search_result_wait_sec,
                appium_auto_start_server=rpa.appium_auto_start_server,
            )
        )
    return jobs


def run_benchmark_lite_rpa(
    verify_config_path: str,
    *,
    device_limit: int = 0,
    expected_devices: int = 0,
) -> Dict[str, Any]:
    """并行在各在线设备上跑「搜索并打开游戏」；device_limit=0 表示 verify 配置中的全部设备。"""
    verify_cfg = load_verify_config(verify_config_path)
    jobs = _build_jobs(verify_cfg, device_limit=device_limit)
    if not jobs:
        return {"ok": False, "dry_run": False, "reports": [], "error": "no devices configured"}

    if expected_devices > 0 and len(jobs) != expected_devices:
        return {
            "ok": False,
            "dry_run": False,
            "flow": FLOW_ID,
            "flow_note_zh": FLOW_NOTE_ZH,
            "reports": [],
            "error": f"RPA 需 {expected_devices} 台设备并行，verify 配置仅 {len(jobs)} 台",
        }

    max_workers = min(len(jobs), max(1, verify_cfg.rpa.max_workers))
    logger.info(
        "[benchmark-lite] 并行 RPA（搜索+打开游戏）%d 台设备 worker=%d flow=%s",
        len(jobs),
        max_workers,
        FLOW_ID,
    )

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
                            "flow": FLOW_ID,
                            "error": str(exc),
                        }
                    )

    ok = all(item.get("ok") for item in reports)
    return {
        "ok": ok,
        "dry_run": False,
        "flow": FLOW_ID,
        "flow_note_zh": FLOW_NOTE_ZH,
        "reports": reports,
    }
