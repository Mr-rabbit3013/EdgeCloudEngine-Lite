from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional

_MODULE_DIR = Path(__file__).resolve().parent
_REPO_ROOT = _MODULE_DIR.parent
CONFIG_FILE_PATH = _MODULE_DIR / "verify_config.json"


@dataclass
class AppConfig:
    package: str
    activity: str
    search_keyword: str
    game_match_text: str
    start_play_button_text: str = "开始玩"
    game_modes: List[str] = field(default_factory=lambda: ["仙人山", "响水滩"])
    game_name: str = "独食"


@dataclass
class DeviceConfig:
    device_id: str
    label: str = ""
    system_port: int = 8200
    appium_port: int = 4723


@dataclass
class RpaConfig:
    appium_host: str = "127.0.0.1"
    dual_appium_server: bool = False
    appium_auto_start_server: bool = True
    session_bootstrap_interval_sec: float = 5.0
    app_launch_wait_sec: float = 10.0
    step_wait_sec: float = 2.0
    search_result_wait_sec: float = 4.0
    mode_select_wait_sec: float = 5.0
    mode_screen_timeout_sec: float = 120.0
    mode_screen_poll_sec: float = 2.0
    mode_sync_timeout_sec: float = 180.0
    mode_sync_post_ready_delay_sec: float = 2.0
    app_launch_retries: int = 3
    max_workers: int = 4
    artifact_subdir: str = "startup_verify_artifacts"


@dataclass
class GameVerifyRef:
    config_file: str = "game_config.json"


@dataclass
class VerifyConfig:
    app: AppConfig
    devices: List[DeviceConfig] = field(default_factory=list)
    rpa: RpaConfig = field(default_factory=RpaConfig)
    game_verify: GameVerifyRef = field(default_factory=GameVerifyRef)


def _resolve_config_path(path: Optional[str] = None) -> Path:
    if path:
        return Path(path).expanduser().resolve()
    env = os.environ.get("STARTUP_VERIFY_CONFIG", "").strip()
    if env:
        return Path(env).expanduser().resolve()
    return CONFIG_FILE_PATH


def resolve_game_config_path(cfg: VerifyConfig) -> Path:
    ref = cfg.game_verify.config_file.strip() or "game_config.json"
    path = Path(ref)
    if path.is_absolute():
        return path
    return _MODULE_DIR / path


def load_verify_config(path: Optional[str] = None) -> VerifyConfig:
    cfg_path = _resolve_config_path(path)
    raw = json.loads(cfg_path.read_text(encoding="utf-8"))
    app_raw = raw.get("app") or {}
    app = AppConfig(
        package=str(app_raw.get("package", "")).strip(),
        activity=str(app_raw.get("activity", "")).strip(),
        search_keyword=str(app_raw.get("search_keyword", "独食")).strip(),
        game_match_text=str(app_raw.get("game_match_text", "独食-独食-android")).strip(),
        start_play_button_text=str(app_raw.get("start_play_button_text", "开始玩")).strip(),
        game_modes=[str(x).strip() for x in (app_raw.get("game_modes") or ["仙人山", "响水滩"]) if str(x).strip()],
        game_name=str(app_raw.get("game_name", app_raw.get("search_keyword", "独食"))).strip(),
    )
    devices: List[DeviceConfig] = []
    for item in raw.get("devices") or []:
        if not isinstance(item, dict):
            continue
        device_id = str(item.get("device_id", "")).strip()
        if not device_id:
            continue
        devices.append(
            DeviceConfig(
                device_id=device_id,
                label=str(item.get("label", device_id)).strip(),
                system_port=int(item.get("system_port", 8200)),
                appium_port=int(item.get("appium_port", 4723)),
            )
        )
    rpa_raw = raw.get("rpa") or {}
    rpa = RpaConfig(
        appium_host=str(rpa_raw.get("appium_host", "127.0.0.1")).strip(),
        dual_appium_server=bool(rpa_raw.get("dual_appium_server", False)),
        appium_auto_start_server=bool(rpa_raw.get("appium_auto_start_server", True)),
        session_bootstrap_interval_sec=float(rpa_raw.get("session_bootstrap_interval_sec", 5.0)),
        app_launch_wait_sec=float(rpa_raw.get("app_launch_wait_sec", 10.0)),
        step_wait_sec=float(rpa_raw.get("step_wait_sec", 2.0)),
        search_result_wait_sec=float(rpa_raw.get("search_result_wait_sec", 4.0)),
        mode_select_wait_sec=float(rpa_raw.get("mode_select_wait_sec", 5.0)),
        mode_screen_timeout_sec=float(rpa_raw.get("mode_screen_timeout_sec", 120.0)),
        mode_screen_poll_sec=float(rpa_raw.get("mode_screen_poll_sec", 2.0)),
        mode_sync_timeout_sec=float(rpa_raw.get("mode_sync_timeout_sec", 180.0)),
        mode_sync_post_ready_delay_sec=float(rpa_raw.get("mode_sync_post_ready_delay_sec", 2.0)),
        app_launch_retries=int(rpa_raw.get("app_launch_retries", 3)),
        max_workers=int(rpa_raw.get("max_workers", 4)),
        artifact_subdir=str(rpa_raw.get("artifact_subdir", "startup_verify_artifacts")).strip(),
    )
    verify_raw = raw.get("game_verify") or {}
    game_verify = GameVerifyRef(
        config_file=str(verify_raw.get("config_file", "game_config.json")).strip(),
    )
    return VerifyConfig(app=app, devices=devices, rpa=rpa, game_verify=game_verify)


def require_devices(cfg: VerifyConfig) -> List[DeviceConfig]:
    if not cfg.devices:
        raise ValueError("verify_config.json devices[] 为空，请配置至少一台设备")
    return cfg.devices


def default_appium_session_caps(device: DeviceConfig, app: AppConfig) -> Dict[str, Any]:
    return {
        "platformName": "Android",
        "udid": device.device_id,
        "deviceName": device.device_id,
        "automationName": "UiAutomator2",
        "systemPort": device.system_port,
        "appPackage": app.package,
        "appActivity": app.activity,
        "noReset": True,
        "newCommandTimeout": 300,
        "skipHiddenApiPolicyChecks": True,
    }


def build_artifact_dir(cfg: VerifyConfig, device_id: str) -> Path:
    safe = device_id.replace(":", "_").replace("/", "_")
    return _REPO_ROOT / "tests" / cfg.rpa.artifact_subdir / safe
