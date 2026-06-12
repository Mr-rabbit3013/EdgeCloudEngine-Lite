"""仅测试四台设备在模式选择页同步点击进入对应模式（不跑完整搜索流程）。"""

from __future__ import annotations

import logging
import sys
import time
import traceback
from concurrent.futures import ProcessPoolExecutor, as_completed
from dataclasses import asdict
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parents[1]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))
_SDK_ROOT = _REPO_ROOT / "DesktopClientSdk"
if _SDK_ROOT.is_dir() and str(_SDK_ROOT) not in sys.path:
    sys.path.insert(0, str(_SDK_ROOT))

from startup_verify.log_setup import setup_logging
from startup_verify.rpa.appium_bootstrap import bootstrap_appium_session, ensure_desktop_sdk_on_path
from startup_verify.rpa.device_runner import DeviceVerifyJob, make_shared_mode_sync_dir
from startup_verify.rpa.tongcheng_flow import click_game_mode
from startup_verify.server.mode_assignment import assign_game_modes
from startup_verify.verify_config import load_verify_config, resolve_game_config_path

logger = logging.getLogger(__name__)


def _run_mode_click(job: DeviceVerifyJob) -> dict:
    report = {"device_id": job.device_id, "label": job.label, "game_mode": job.game_mode, "ok": False}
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
        click_game_mode(
            job.game_mode,
            all_modes=list(job.game_modes),
            all_device_ids=list(job.all_device_ids),
            device_id=job.device_id,
            mode_sync_dir=job.mode_sync_dir,
            mode_sync_post_ready_delay_sec=job.mode_sync_post_ready_delay_sec,
            mode_sync_timeout_sec=job.mode_sync_timeout_sec,
            device_label=job.label,
            app_package=job.app_package,
            app_activity=job.app_activity,
            search_keyword=job.search_keyword,
            game_match_text=job.game_match_text,
            start_play_button_text=job.start_play_button_text,
            app_launch_wait_sec=job.app_launch_wait_sec,
            app_launch_retries=job.app_launch_retries,
            mode_wait_sec=0.0,
            step_wait_sec=job.step_wait_sec,
            search_result_wait_sec=job.search_result_wait_sec,
            mode_screen_timeout_sec=30.0,
            mode_screen_poll_sec=1.0,
            artifact_dir=Path(job.artifact_dir) / "mode_click_live",
        )
        from auto_engine_client.api.appium.automator import snapshot

        out = Path(job.artifact_dir) / "mode_click_live" / "after_mode_click.png"
        out.parent.mkdir(parents=True, exist_ok=True)
        snapshot(str(out))
        report["ok"] = True
        report["after_screenshot"] = str(out)
    except Exception as exc:
        report["error"] = str(exc)
        report["traceback"] = traceback.format_exc()
    finally:
        try:
            from auto_engine_client.api.appium.automator import stop_webdriver

            stop_webdriver()
        except Exception:
            pass
    return report


def main() -> int:
    setup_logging()
    cfg = load_verify_config()
    mode_assignments = assign_game_modes([d.device_id for d in cfg.devices], cfg.app.game_modes)
    sync_dir = make_shared_mode_sync_dir(cfg)
    all_device_ids = [d.device_id for d in cfg.devices]

    jobs: list[DeviceVerifyJob] = []
    for device in cfg.devices:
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
                game_mode=mode_assignments[device.device_id],
                game_name=cfg.app.game_name,
                game_config_path=str(resolve_game_config_path(cfg)),
                execute=True,
                config_path=str(_REPO_ROOT / "startup_verify" / "verify_config.json"),
                app_launch_wait_sec=cfg.rpa.app_launch_wait_sec,
                step_wait_sec=cfg.rpa.step_wait_sec,
                search_result_wait_sec=cfg.rpa.search_result_wait_sec,
                mode_select_wait_sec=0.0,
                mode_screen_timeout_sec=cfg.rpa.mode_screen_timeout_sec,
                mode_screen_poll_sec=cfg.rpa.mode_screen_poll_sec,
                mode_sync_timeout_sec=cfg.rpa.mode_sync_timeout_sec,
                game_modes=list(cfg.app.game_modes),
                all_device_ids=all_device_ids,
                mode_sync_dir=str(sync_dir),
                mode_sync_post_ready_delay_sec=cfg.rpa.mode_sync_post_ready_delay_sec,
                app_launch_retries=cfg.rpa.app_launch_retries,
                appium_auto_start_server=cfg.rpa.appium_auto_start_server,
                artifact_dir=str(_REPO_ROOT / "tests" / cfg.rpa.artifact_subdir / device.device_id.replace(":", "_").replace("/", "_")),
            )
        )

    logger.info("mode assignments: %s", mode_assignments)
    logger.info("sync_dir: %s", sync_dir)

    reports = []
    with ProcessPoolExecutor(max_workers=4) as pool:
        futures = {pool.submit(_run_mode_click, job): job for job in jobs}
        for future in as_completed(futures):
            reports.append(future.result())

    ok = all(r.get("ok") for r in reports)
    for r in reports:
        status = "OK" if r.get("ok") else "FAIL"
        logger.info("[%s] %s mode=%s err=%s", status, r.get("label"), r.get("game_mode"), r.get("error", ""))
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
