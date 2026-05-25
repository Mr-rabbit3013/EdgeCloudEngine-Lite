# -*- coding: utf-8 -*-
"""
与 ``tests/android_remote_engine_mount_sample_test.py`` 对齐的 Appium 启动流程：

- 将 ``DesktopClientSdk`` 加入 ``sys.path``
- 读取 ``auto_engine_appium_config.json`` 写入 ``ANDROID_SDK_ROOT`` / ``ANDROID_HOME``
- ``ensure_appium_environment`` → ``init_appium`` → ``sleep`` → ``start_app``（微信）

业务脚本应先调用 ``bootstrap_appium_for_wechat()``，再使用 ``WeChatChannelsNav`` / ``AppiumBehaviorAExecutor``。
"""

from __future__ import annotations

import json
import logging
import os
import sys
import time
from pathlib import Path
from typing import Any, Dict, Optional
import random

from wechat_channel_live.rpa.wechat_live_ui_config import WeChatLiveUIConfig
import subprocess

logger = logging.getLogger(__name__)

_REPO_ROOT = Path(__file__).resolve().parents[2]
_SDK_ROOT = _REPO_ROOT / "DesktopClientSdk"
_TESTS_DIR = _REPO_ROOT / "tests"


def repo_root() -> Path:
    return _REPO_ROOT


def sdk_root() -> Path:
    return _SDK_ROOT


def ensure_desktop_sdk_on_path() -> Path:
    """与样例一致：保证可 ``import auto_engine_client``。"""
    if _SDK_ROOT.is_dir() and str(_SDK_ROOT) not in sys.path:
        sys.path.insert(0, str(_SDK_ROOT))
    return _REPO_ROOT


def _load_ui_from_scheduling_config() -> WeChatLiveUIConfig:
    """未传入 ui 时，从 scheduling_config.json 的 wechat_ui 段加载。"""
    from wechat_channel_live.scheduling_config import load_scheduling_config
    from wechat_channel_live.scheduler_runner import apply_wechat_ui_overrides

    cfg = load_scheduling_config()
    return apply_wechat_ui_overrides(WeChatLiveUIConfig(), cfg.wechat_ui)


def load_sdk_env() -> None:
    """与样例 ``_load_sdk_env`` 相同查找顺序。"""
    ensure_desktop_sdk_on_path()
    for base in (_TESTS_DIR, _SDK_ROOT / "tests", _REPO_ROOT):
        p = base / "auto_engine_appium_config.json"
        if not p.exists():
            continue
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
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


def build_wechat_desired_caps(
    device: str,
    ui: WeChatLiveUIConfig,
    *,
    system_port: Optional[int] = None,
    extra_caps: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    caps: Dict[str, Any] = {
        "platformName": "Android",
        "platformVersion": ui.platform_version,
        "deviceName": device,
        "udid": device,
        "automationName": "UiAutomator2",
        "appPackage": ui.wechat_package,
        "appActivity": ui.main_launcher_activity,
        "noReset": True,
        "newCommandTimeout": 300,
        # 部分 OEM/未 root 设备无 WRITE_SECURE_SETTINGS，跳过 hidden_api_policy 检查
        "skipHiddenApiPolicyChecks": True,
    }
    if system_port is not None:
        caps["systemPort"] = int(system_port)
    if extra_caps:
        caps.update(extra_caps)
    return caps


def bootstrap_appium_to_live_search(
    ui: WeChatLiveUIConfig,
    *,
    host: Optional[str] = None,
    port: Optional[int] = None,
    device: Optional[str] = None,
    system_port: Optional[int] = None,
    extra_caps: Optional[Dict[str, Any]] = None,
    base_path: str = "/",
    auto_start_server: bool = True,
    check_plugin: bool = False,
    wait_seconds: int = 8,
) -> str:
    """
    启动 Appium、打开微信并导航到直播搜索输入态（尚未输入直播间关键词）。
    返回解析后的 ADB 设备序列号。
    """
    load_sdk_env()

    from auto_engine_client.api.appium.automator import click, init_appium, start_app
    from auto_engine_client.drivers.appium_impl import ensure_appium_environment

    from wechat_channel_live.scheduling_config import resolve_device_serial

    host = os.environ.get("APPIUM_HOST", "127.0.0.1") if host is None else host
    port = int(os.environ.get("APPIUM_PORT", "4723")) if port is None else int(port)
    device = resolve_device_serial(device)

    logger.info(
        "[bootstrap] device=%s appium=%s:%s systemPort=%s auto_start=%s",
        device,
        host,
        port,
        system_port,
        auto_start_server,
    )

    ensure_appium_environment(
        host=host,
        port=port,
        base_path=base_path,
        auto_start_server=auto_start_server,
        check_plugin=check_plugin,
        wait_seconds=wait_seconds,
    )
    caps = build_wechat_desired_caps(
        device, ui, system_port=system_port, extra_caps=extra_caps
    )
    logger.info(
        "[bootstrap] desired_caps skipHiddenApiPolicyChecks=%s systemPort=%s",
        caps.get("skipHiddenApiPolicyChecks"),
        caps.get("systemPort"),
    )
    init_appium(remote_url=f"http://{host}:{port}/wd/hub", desired_caps=caps)
    time.sleep(float(ui.appium_stabilize_sleep_sec))
    start_app(ui.wechat_package, ui.main_launcher_activity)
    time.sleep(random.uniform(ui.appium_after_start_app_sleep_first_sec, ui.appium_after_start_app_sleep_end_sec))
    click(*ui.apply_coordinate_jitter(ui.discover_coordinate[0], ui.discover_coordinate[1]))
    time.sleep(random.uniform(ui.appium_after_start_app_sleep_first_sec, ui.appium_after_start_app_sleep_end_sec))
    click(*ui.apply_coordinate_jitter(ui.live_tab_coordinate[0], ui.live_tab_coordinate[1]))
    time.sleep(random.uniform(ui.appium_after_start_app_sleep_first_sec, ui.appium_after_start_app_sleep_end_sec))
    click(*ui.apply_coordinate_jitter(ui.live_tab_search[0], ui.live_tab_search[1]))
    time.sleep(random.uniform(ui.appium_after_start_app_sleep_first_sec, ui.appium_after_start_app_sleep_end_sec))
    click(*ui.apply_coordinate_jitter(ui.live_tab_search_button[0], ui.live_tab_search_button[1]))
    time.sleep(random.uniform(ui.appium_after_start_app_sleep_first_sec, ui.appium_after_start_app_sleep_end_sec))
    return device


def enter_live_room_from_search(
    ui: WeChatLiveUIConfig,
    device: str,
    live_room_name: str,
    *,
    send_initial_message: bool = False,
) -> None:
    """在直播搜索输入态下，按关键词搜索并进入直播间。"""
    from auto_engine_client.api.appium.automator import click

    room = (live_room_name or ui.live_room or "").strip()
    if not room:
        logger.warning("[bootstrap] 未配置直播间搜索词，跳过进房")
        return

    click(*ui.apply_coordinate_jitter(ui.live_tab_search[0], ui.live_tab_search[1]))
    time.sleep(random.uniform(ui.appium_after_start_app_sleep_first_sec, ui.appium_after_start_app_sleep_end_sec))
    click(*ui.apply_coordinate_jitter(ui.live_tab_search_button[0], ui.live_tab_search_button[1]))
    time.sleep(random.uniform(ui.appium_after_start_app_sleep_first_sec, ui.appium_after_start_app_sleep_end_sec))
    subprocess.call(
        f"adb -s {device} shell am broadcast -a ADB_INPUT_TEXT --es msg {room}",
        shell=True,
    )
    logger.info("[bootstrap] 搜索直播间: %s", room)
    time.sleep(random.uniform(ui.appium_after_start_app_sleep_first_sec, ui.appium_after_start_app_sleep_end_sec))
    click(*ui.apply_coordinate_jitter(ui.live_tab_search_text[0], ui.live_tab_search_text[1]))
    time.sleep(random.uniform(ui.appium_after_start_app_sleep_first_sec, ui.appium_after_start_app_sleep_end_sec))
    click(*ui.apply_coordinate_jitter(ui.live_room_card_coordinate[0], ui.live_room_card_coordinate[1]))
    time.sleep(random.uniform(ui.appium_after_start_app_sleep_first_sec, ui.appium_after_start_app_sleep_end_sec))
    click(*ui.apply_coordinate_jitter(ui.live_cancel_ads[0], ui.live_cancel_ads[1]))
    time.sleep(random.uniform(ui.appium_after_start_app_sleep_first_sec, ui.appium_after_start_app_sleep_end_sec))
    click(*ui.apply_coordinate_jitter(ui.live_chat_button[0], ui.live_chat_button[1]))
    time.sleep(random.uniform(ui.appium_after_start_app_sleep_first_sec, ui.appium_after_start_app_sleep_end_sec))
    if send_initial_message and ui.live_message:
        subprocess.call(
            f"adb -s {device} shell am broadcast -a ADB_INPUT_TEXT --es msg {ui.live_message}",
            shell=True,
        )
        time.sleep(random.uniform(ui.appium_after_start_app_sleep_first_sec, ui.appium_after_start_app_sleep_end_sec))
        click(*ui.apply_coordinate_jitter(ui.live_message_send[0], ui.live_message_send[1]))


def bootstrap_appium_for_wechat(
    ui: Optional[WeChatLiveUIConfig] = None,
    *,
    host: Optional[str] = None,
    port: Optional[int] = None,
    device: Optional[str] = None,
    base_path: str = "/",
    auto_start_server: bool = True,
    check_plugin: bool = False,
    wait_seconds: int = 8,
    live_room_name: Optional[str] = None,
    send_initial_message: bool = True,
) -> None:
    """
    等价于样例 ``main()`` 中 ``_load_sdk_env`` + ``ensure_appium_environment`` + ``init_appium`` + ``start_app`` 段。
    """
    ui = ui or _load_ui_from_scheduling_config()
    resolved_device = bootstrap_appium_to_live_search(
        ui,
        host=host,
        port=port,
        device=device,
        base_path=base_path,
        auto_start_server=auto_start_server,
        check_plugin=check_plugin,
        wait_seconds=wait_seconds,
    )
    enter_live_room_from_search(
        ui,
        resolved_device,
        live_room_name or ui.live_room,
        send_initial_message=send_initial_message,
    )




def shutdown_appium_session() -> None:
    """与样例末尾 ``stop_webdriver`` 一致。"""
    ensure_desktop_sdk_on_path()
    from auto_engine_client.api.appium.automator import stop_webdriver

    stop_webdriver()


def dump_and_snapshot(out_dir: Optional[Path] = None, prefix: str = "wechat_rpa") -> Dict[str, str]:
    """可选调试：与样例相同调用 ``dump`` / ``snapshot``。"""
    ensure_desktop_sdk_on_path()
    from auto_engine_client.api.appium.automator import dump, snapshot

    out = out_dir or _TESTS_DIR
    out.mkdir(parents=True, exist_ok=True)
    xml_path = out / f"{prefix}_dump.xml"
    png_path = out / f"{prefix}_snapshot.png"
    dump(str(xml_path))
    snapshot(str(png_path))
    return {"dump": str(xml_path), "snapshot": str(png_path)}
