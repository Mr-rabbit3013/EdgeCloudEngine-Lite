from __future__ import annotations

import logging
import time
import traceback
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional

from startup_verify.rpa.appium_bootstrap import bootstrap_appium_session, ensure_desktop_sdk_on_path
from startup_verify.server.mode_assignment import assign_game_modes
from startup_verify.server.mode_sync import make_mode_sync_dir
from startup_verify.verify_config import VerifyConfig, build_artifact_dir, resolve_game_config_path

_REPO_ROOT = Path(__file__).resolve().parents[2]

logger = logging.getLogger(__name__)


def make_shared_mode_sync_dir(cfg: VerifyConfig) -> Path:
    return make_mode_sync_dir(_REPO_ROOT / "tests" / cfg.rpa.artifact_subdir)


@dataclass
class DeviceVerifyJob:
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
    game_mode: str
    game_name: str
    game_config_path: str
    execute: bool
    config_path: str
    startup_delay_sec: float = 0.0
    app_launch_wait_sec: float = 10.0
    step_wait_sec: float = 2.0
    search_result_wait_sec: float = 4.0
    mode_select_wait_sec: float = 5.0
    mode_screen_timeout_sec: float = 120.0
    mode_screen_poll_sec: float = 2.0
    mode_sync_timeout_sec: float = 180.0
    game_modes: List[str] = field(default_factory=list)
    all_device_ids: List[str] = field(default_factory=list)
    mode_sync_dir: str = ""
    mode_sync_post_ready_delay_sec: float = 2.0
    app_launch_retries: int = 3
    appium_auto_start_server: bool = True
    artifact_dir: str = ""


def build_device_verify_jobs(
    cfg: VerifyConfig,
    *,
    execute: bool,
    config_path: Path,
    mode_assignments: Optional[Dict[str, str]] = None,
    sync_dir: Optional[Path] = None,
) -> List[DeviceVerifyJob]:
    if mode_assignments is None:
        mode_assignments = assign_game_modes(
            [d.device_id for d in cfg.devices],
            cfg.app.game_modes,
        )
    jobs: List[DeviceVerifyJob] = []
    all_device_ids = [d.device_id for d in cfg.devices]
    if execute and sync_dir is None:
        sync_dir = make_shared_mode_sync_dir(cfg)
    for device in cfg.devices:
        game_mode = mode_assignments.get(device.device_id)
        if not game_mode:
            raise ValueError(f"设备 {device.device_id} 未分配到游戏模式")
        jobs.append(
            DeviceVerifyJob(
                device_id=device.device_id,
                label=device.label or device.device_id,
                system_port=device.system_port,
                appium_port=device.appium_port,
                appium_host=cfg.rpa.appium_host,
                app_package=cfg.app.package,
                app_activity=cfg.app.activity,
                search_keyword=cfg.app.search_keyword,
                game_match_text=cfg.app.game_match_text,
                start_play_button_text=cfg.app.start_play_button_text,
                game_mode=game_mode,
                game_name=cfg.app.game_name,
                game_config_path=str(resolve_game_config_path(cfg)),
                execute=execute,
                config_path=str(config_path),
                startup_delay_sec=0.0,
                app_launch_wait_sec=cfg.rpa.app_launch_wait_sec,
                step_wait_sec=cfg.rpa.step_wait_sec,
                search_result_wait_sec=cfg.rpa.search_result_wait_sec,
                mode_select_wait_sec=cfg.rpa.mode_select_wait_sec,
                mode_screen_timeout_sec=cfg.rpa.mode_screen_timeout_sec,
                mode_screen_poll_sec=cfg.rpa.mode_screen_poll_sec,
                mode_sync_timeout_sec=cfg.rpa.mode_sync_timeout_sec,
                game_modes=list(cfg.app.game_modes),
                all_device_ids=all_device_ids,
                mode_sync_dir=str(sync_dir) if sync_dir else "",
                mode_sync_post_ready_delay_sec=cfg.rpa.mode_sync_post_ready_delay_sec,
                app_launch_retries=cfg.rpa.app_launch_retries,
                appium_auto_start_server=cfg.rpa.appium_auto_start_server,
                artifact_dir=str(build_artifact_dir(cfg, device.device_id)),
            )
        )
    return jobs


def _empty_device_report(device_id: str, label: str = "") -> Dict[str, Any]:
    return {
        "device_id": device_id,
        "label": label,
        "ok": False,
        "error": "",
        "steps": [],
    }


def run_device_verify_job(job: DeviceVerifyJob) -> Dict[str, Any]:
    report = _empty_device_report(job.device_id, job.label)
    report["game_mode"] = job.game_mode
    if not job.execute:
        report["ok"] = True
        report["dry_run"] = True
        return report

    if job.startup_delay_sec > 0:
        time.sleep(job.startup_delay_sec)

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
        from startup_verify.rpa.tongcheng_flow import run_tongcheng_search_flow

        flow_result = run_tongcheng_search_flow(
            app_package=job.app_package,
            app_activity=job.app_activity,
            search_keyword=job.search_keyword,
            game_match_text=job.game_match_text,
            start_play_button_text=job.start_play_button_text,
            game_mode=job.game_mode,
            game_name=job.game_name,
            game_config_path=job.game_config_path,
            app_launch_wait_sec=job.app_launch_wait_sec,
            app_launch_retries=job.app_launch_retries,
            step_wait_sec=job.step_wait_sec,
            search_result_wait_sec=job.search_result_wait_sec,
            mode_select_wait_sec=job.mode_select_wait_sec,
            mode_screen_timeout_sec=job.mode_screen_timeout_sec,
            mode_screen_poll_sec=job.mode_screen_poll_sec,
            mode_sync_timeout_sec=job.mode_sync_timeout_sec,
            mode_sync_dir=job.mode_sync_dir,
            mode_sync_post_ready_delay_sec=job.mode_sync_post_ready_delay_sec,
            game_modes=list(job.game_modes or []),
            all_device_ids=list(job.all_device_ids or []),
            device_id=job.device_id,
            device_label=job.label or job.device_id,
            artifact_dir=Path(job.artifact_dir) if job.artifact_dir else None,
        )
        report["startup_result"] = flow_result
        report["ok"] = bool(flow_result.get("startup_success"))
        report["artifact_dir"] = job.artifact_dir
        if not report["ok"]:
            report["error"] = flow_result.get("message", "开局不成功")
    except Exception as exc:
        report["ok"] = False
        report["error"] = str(exc)
        report["traceback"] = traceback.format_exc()
        logger.exception("[RPA] device=%s failed: %s", job.device_id, exc)
    finally:
        try:
            from auto_engine_client.api.appium.automator import stop_webdriver

            stop_webdriver()
        except Exception:
            pass
    return report


def serialize_job(job: DeviceVerifyJob) -> Dict[str, Any]:
    return asdict(job)
