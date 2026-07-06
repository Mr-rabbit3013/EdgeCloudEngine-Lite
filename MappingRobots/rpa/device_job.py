from __future__ import annotations

import logging
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List

logger = logging.getLogger(__name__)

_REPO_ROOT = Path(__file__).resolve().parents[2]


def _ensure_paths() -> None:
    if str(_REPO_ROOT) not in sys.path:
        sys.path.insert(0, str(_REPO_ROOT))
    sdk_root = _REPO_ROOT / "DesktopClientSdk"
    if sdk_root.is_dir() and str(sdk_root) not in sys.path:
        sys.path.insert(0, str(sdk_root))


@dataclass
class MirrorDeviceJob:
    game_abbr: str
    actor: Dict[str, Any]
    app_package: str
    app_activity: str
    verify_config_path: str
    rpa_params: Dict[str, Any]
    device_id: str
    device_label: str
    system_port: int
    appium_port: int
    appium_host: str
    appium_auto_start_server: bool = True
    rpa_exec_id: str = ""
    case_run_id: str = ""
    case_ids: List[str] = field(default_factory=list)
    artifact_dir: str = ""
    startup_delay_sec: float = 0.0
    ocr_api_url: str = ""
    ocr_serve_host: str = ""
    ocr_timeout_sec: float = 60.0
    ocr_retries: int = 3
    area_catalog: Dict[str, Any] = field(default_factory=dict)


def run_mirror_device_job(job: MirrorDeviceJob) -> Dict[str, Any]:
    """子进程入口：每台设备独立 Appium session（与 startup_verify 一致）。"""
    _ensure_paths()
    from MappingRobots.core.area_catalog import AreaCatalog
    from MappingRobots.core.game_catalog import load_game_profile
    from MappingRobots.core.models import CaseActor
    from MappingRobots.core.ocr_client import OcrSettings, RemoteOcrClient
    from MappingRobots.rpa.mirror_flow import run_mirror_device_flow
    from startup_verify.rpa.appium_bootstrap import bootstrap_appium_session, ensure_desktop_sdk_on_path

    if job.startup_delay_sec > 0:
        time.sleep(job.startup_delay_sec)

    game = load_game_profile(job.game_abbr, area_catalog=AreaCatalog.from_dict(job.area_catalog) if job.area_catalog else None)
    actor = CaseActor.from_dict(job.actor)
    artifact_dir = Path(job.artifact_dir) if job.artifact_dir else None
    ocr_settings = OcrSettings(
        api_url=job.ocr_api_url,
        serve_host=job.ocr_serve_host,
        timeout_sec=job.ocr_timeout_sec,
        retries=job.ocr_retries,
    )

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
        with RemoteOcrClient(ocr_settings) as ocr_client:
            return run_mirror_device_flow(
                game=game,
                actor=actor,
                app_package=job.app_package,
                app_activity=job.app_activity,
                verify_config_path=job.verify_config_path,
                rpa_params=job.rpa_params,
                device_id=job.device_id,
                device_label=job.device_label,
                ocr_client=ocr_client,
                artifact_dir=artifact_dir,
                rpa_exec_id=job.rpa_exec_id,
                case_run_id=job.case_run_id,
                case_ids=list(job.case_ids),
                area_catalog=job.area_catalog,
            )
    except Exception as exc:
        logger.exception("[RPA] device=%s failed: %s", job.device_id, exc)
        return {
            "rpa_exec_id": job.rpa_exec_id,
            "case_run_id": job.case_run_id,
            "case_ids": list(job.case_ids),
            "device_id": job.device_id,
            "label": job.device_label,
            "room_id": actor.room_id,
            "ok": False,
            "error": str(exc),
            "steps": [],
            "polls": [],
        }
    finally:
        try:
            from auto_engine_client.api.appium.automator import stop_webdriver

            stop_webdriver()
        except Exception:
            pass
