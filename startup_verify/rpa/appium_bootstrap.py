from __future__ import annotations

import json
import logging
import os
import sys
import time
from pathlib import Path
from typing import Any, Dict, Optional

_REPO_ROOT = Path(__file__).resolve().parents[2]
_SDK_ROOT = _REPO_ROOT / "DesktopClientSdk"

logger = logging.getLogger(__name__)


def repo_root() -> Path:
    return _REPO_ROOT


def sdk_root() -> Path:
    return _SDK_ROOT


def ensure_desktop_sdk_on_path() -> Path:
    if _SDK_ROOT.is_dir() and str(_SDK_ROOT) not in sys.path:
        sys.path.insert(0, str(_SDK_ROOT))
    return _SDK_ROOT


def load_sdk_env() -> None:
    candidates = [
        _REPO_ROOT / "auto_engine_appium_config.json",
        _SDK_ROOT / "tests" / "auto_engine_appium_config.json",
        Path(r"D:\software\android_sdk\android-sdk-windows"),
    ]
    for base in (_REPO_ROOT, _SDK_ROOT / "tests"):
        cfg = base / "auto_engine_appium_config.json"
        if not cfg.exists():
            continue
        try:
            data = json.loads(cfg.read_text(encoding="utf-8"))
        except Exception:
            continue
        if not isinstance(data, dict):
            continue
        root = data.get("android_sdk_root") or data.get("ANDROID_SDK_ROOT") or data.get("ANDROID_HOME")
        if isinstance(root, str):
            root = os.path.expanduser(root.strip())
            if root and os.path.isdir(root):
                os.environ["ANDROID_SDK_ROOT"] = root
                os.environ["ANDROID_HOME"] = root
                return

    fallback = Path(r"D:\software\android_sdk\android-sdk-windows")
    if fallback.is_dir():
        os.environ["ANDROID_SDK_ROOT"] = str(fallback)
        os.environ["ANDROID_HOME"] = str(fallback)


def build_desired_caps(
    device_id: str,
    *,
    app_package: str,
    app_activity: str,
    system_port: int,
    extra_caps: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    caps: Dict[str, Any] = {
        "platformName": "Android",
        "udid": device_id,
        "deviceName": device_id,
        "automationName": "UiAutomator2",
        "systemPort": system_port,
        "appPackage": app_package,
        "appActivity": app_activity,
        "noReset": True,
        "autoLaunch": False,
        "dontStopAppOnReset": True,
        "newCommandTimeout": 300,
        "skipHiddenApiPolicyChecks": True,
    }
    if extra_caps:
        caps.update(extra_caps)
    return caps


def warmup_appium_session(
    *,
    host: str,
    port: int,
    device_id: str,
    system_port: int,
    app_package: str,
    app_activity: str,
    auto_start_server: bool = True,
    wait_seconds: float = 8.0,
) -> None:
    ensure_desktop_sdk_on_path()
    load_sdk_env()
    from auto_engine_client.drivers.appium_impl import ensure_appium_environment
    from auto_engine_client.api.appium.automator import init_appium, stop_webdriver

    ensure_appium_environment(
        host=host,
        port=port,
        base_path="/",
        auto_start_server=auto_start_server,
        check_plugin=False,
        wait_seconds=wait_seconds,
    )
    caps = build_desired_caps(
        device_id,
        app_package=app_package,
        app_activity=app_activity,
        system_port=system_port,
    )
    init_appium(remote_url=f"http://{host}:{port}/", desired_caps=caps)
    time.sleep(1.0)
    stop_webdriver()


def bootstrap_appium_session(
    *,
    host: str,
    port: int,
    device_id: str,
    system_port: int,
    app_package: str,
    app_activity: str,
    auto_start_server: bool = True,
    wait_seconds: float = 8.0,
) -> None:
    ensure_desktop_sdk_on_path()
    load_sdk_env()
    from auto_engine_client.drivers.appium_impl import ensure_appium_environment
    from auto_engine_client.api.appium.automator import init_appium

    ensure_appium_environment(
        host=host,
        port=port,
        base_path="/",
        auto_start_server=auto_start_server,
        check_plugin=False,
        wait_seconds=wait_seconds,
    )
    caps = build_desired_caps(
        device_id,
        app_package=app_package,
        app_activity=app_activity,
        system_port=system_port,
    )
    init_appium(remote_url=f"http://{host}:{port}/", desired_caps=caps)
    logger.info("[RPA] Appium session ready device=%s port=%s", device_id, port)
