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


def _load_ui_from_scheduling_config(device: Optional[str] = None) -> WeChatLiveUIConfig:
    """未传入 ui 时，从 scheduling_config.json 统一装配（可按 device_id 取坐标预设）。"""
    from wechat_channel_live.scheduling_config import (
        build_wechat_live_ui,
        find_device,
        load_scheduling_config,
    )

    cfg = load_scheduling_config()
    dev = find_device(cfg, device) if device else None
    return build_wechat_live_ui(cfg, dev)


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
    force_app_launch: bool = True,
) -> Dict[str, Any]:
    caps: Dict[str, Any] = {
        "platformName": "Android",
        "platformVersion": ui.platform_version,
        "deviceName": device,
        "udid": device,
        "automationName": "UiAutomator2",
        "appPackage": ui.wechat_package,
        "appActivity": ui.main_launcher_activity,
        "forceAppLaunch": force_app_launch,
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


def warmup_appium_session(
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
    wait_seconds: int = 10,
) -> str:
    """
    串行预建 Appium 会话：仅完成 UiAutomator2/Settings 安装与握手后立即释放。

    用于多设备并发前在主进程按设备依次 warmup，降低 ``Appium Settings app is not running`` 概率。
    不启动微信、不导航。
    """
    load_sdk_env()

    from auto_engine_client.api.appium.automator import init_appium, stop_webdriver
    from auto_engine_client.drivers.appium_impl import ensure_appium_environment

    from wechat_channel_live.scheduling_config import resolve_device_serial

    host = os.environ.get("APPIUM_HOST", "127.0.0.1") if host is None else host
    port = int(os.environ.get("APPIUM_PORT", "4723")) if port is None else int(port)
    device = resolve_device_serial(device)

    logger.info(
        "[bootstrap][warmup] device=%s appium=%s:%s systemPort=%s",
        device,
        host,
        port,
        system_port,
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
        device,
        ui,
        system_port=system_port,
        extra_caps=extra_caps,
        force_app_launch=False,
    )
    init_appium(remote_url=f"http://{host}:{port}/wd/hub", desired_caps=caps)
    time.sleep(1.0)
    stop_webdriver()
    logger.info("[bootstrap][warmup] device=%s 预建会话完成并已释放", device)
    return device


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
    navigate_to_live_search: bool = True,
    resume_in_live_room: bool = False,
    wechat_instance: Optional[Any] = None,
) -> str:
    """
    启动 Appium、打开微信；默认再导航到直播搜索输入态。

    ``resume_in_live_room=True``：账号已在直播间，不重启微信、不导航（仅重建 Appium 会话）。
    ``navigate_to_live_search=False`` 且 ``resume_in_live_room=False`` 时仍会 ``start_app``（旧兼容行为）。
    ``wechat_instance``：账号绑定的微信身份（主微信 / 分身）；分身会先 adb 拉起再附着 Appium。

    **退场禁止走本函数的上述组合**；到期退场须调用 ``bootstrap_appium_for_exit``（永不 start_app）。
    返回解析后的 ADB 设备序列号。
    """
    from wechat_channel_live.wechat_identity import apply_instance_to_ui, prepare_wechat_launch

    load_sdk_env()

    from auto_engine_client.api.appium.automator import click, init_appium, start_app
    from auto_engine_client.drivers.appium_impl import ensure_appium_environment

    from wechat_channel_live.scheduling_config import resolve_device_serial

    host = os.environ.get("APPIUM_HOST", "127.0.0.1") if host is None else host
    port = int(os.environ.get("APPIUM_PORT", "4723")) if port is None else int(port)
    device = resolve_device_serial(device)

    skip_start_app = False
    if wechat_instance is not None:
        ui = apply_instance_to_ui(ui, wechat_instance)
        skip_start_app = prepare_wechat_launch(
            device,
            wechat_instance,
            resume_in_live_room=resume_in_live_room,
        )

    # resume_in_live_room：已在直播间，跳过 start_app 与导航。
    # skip_start_app：分身已由 adb 拉起，仅跳过 start_app；导航（发现/直播/搜索）仍应执行。
    if resume_in_live_room:
        navigate_to_live_search = False

    logger.info(
        "[bootstrap] device=%s appium=%s:%s systemPort=%s auto_start=%s "
        "navigate=%s resume_in_live_room=%s skip_start_app=%s wechat_instance=%s",
        device,
        host,
        port,
        system_port,
        auto_start_server,
        navigate_to_live_search,
        resume_in_live_room,
        skip_start_app,
        wechat_instance.to_log_label() if wechat_instance is not None else "main(default)",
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
        device,
        ui,
        system_port=system_port,
        extra_caps=extra_caps,
        force_app_launch=not resume_in_live_room and not skip_start_app,
    )
    logger.info(
        "[bootstrap] desired_caps forceAppLaunch=%s skipHiddenApiPolicyChecks=%s systemPort=%s",
        caps.get("forceAppLaunch"),
        caps.get("skipHiddenApiPolicyChecks"),
        caps.get("systemPort"),
    )
    init_appium(remote_url=f"http://{host}:{port}/wd/hub", desired_caps=caps)
    time.sleep(float(ui.appium_stabilize_sleep_sec))
    if resume_in_live_room or skip_start_app:
        if skip_start_app and not resume_in_live_room:
            logger.info(
                "[bootstrap] skip_start_app=True（分身 adb 已拉起），跳过 start_app，继续导航点击"
            )
        else:
            logger.info(
                "[bootstrap] resume_in_live_room=True，跳过 start_app 与导航（假定微信仍在直播间）"
            )
    else:
        start_app(ui.wechat_package, ui.main_launcher_activity)
        time.sleep(
            random.uniform(
                ui.appium_after_start_app_sleep_first_sec,
                ui.appium_after_start_app_sleep_end_sec,
            )
        )
    if navigate_to_live_search:
        click(*ui.apply_coordinate_jitter(ui.discover_coordinate[0], ui.discover_coordinate[1]))
        time.sleep(random.uniform(ui.appium_after_start_app_sleep_first_sec, ui.appium_after_start_app_sleep_end_sec))
        click(*ui.apply_coordinate_jitter(ui.live_tab_coordinate[0], ui.live_tab_coordinate[1]))
        time.sleep(random.uniform(ui.appium_after_start_app_sleep_first_sec, ui.appium_after_start_app_sleep_end_sec))
        click(*ui.apply_coordinate_jitter(ui.live_tab_search[0], ui.live_tab_search[1]))
        time.sleep(random.uniform(ui.appium_after_start_app_sleep_first_sec, ui.appium_after_start_app_sleep_end_sec))
        click(*ui.apply_coordinate_jitter(ui.live_tab_search_button[0], ui.live_tab_search_button[1]))
        time.sleep(random.uniform(ui.appium_after_start_app_sleep_first_sec, ui.appium_after_start_app_sleep_end_sec))
    else:
        logger.info("[bootstrap] navigate_to_live_search=False，跳过导航点击")
    return device


def bootstrap_appium_for_exit(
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
    wechat_instance: Optional[Any] = None,
) -> str:
    """
    退场专用 bootstrap：仅重建 Appium 会话，**禁止** ``start_app`` / 导航。

    假定微信仍在直播间内，供 ``exit_live_room`` 点击退出坐标使用。
    调用方勿改为 ``bootstrap_appium_to_live_search(navigate=False, resume=False)``。
    """
    logger.info(
        "[bootstrap][exit] device=%s 退场续接会话（不启动微信、不导航）",
        device or ui.device_id or "-",
    )
    return bootstrap_appium_to_live_search(
        ui,
        host=host,
        port=port,
        device=device,
        system_port=system_port,
        extra_caps=extra_caps,
        base_path=base_path,
        auto_start_server=auto_start_server,
        check_plugin=check_plugin,
        wait_seconds=wait_seconds,
        navigate_to_live_search=False,
        resume_in_live_room=True,
        wechat_instance=wechat_instance,
    )


def switch_wechat_instance_and_bootstrap(
    ui: WeChatLiveUIConfig,
    *,
    device: str,
    wechat_instance: Any,
    navigate_to_live_search: bool = True,
    resume_in_live_room: bool = False,
    **bootstrap_kwargs: Any,
) -> str:
    """关闭当前 Appium 会话，切换账号微信身份后重新 bootstrap。"""
    from wechat_channel_live.wechat_identity import WeChatInstanceSpec

    if not isinstance(wechat_instance, WeChatInstanceSpec):
        raise TypeError("wechat_instance 必须是 WeChatInstanceSpec")
    logger.info(
        "[bootstrap][switch] device=%s 切换微信身份 %s navigate=%s resume=%s",
        device,
        wechat_instance.to_log_label(),
        navigate_to_live_search,
        resume_in_live_room,
    )
    shutdown_appium_session()
    kwargs = dict(bootstrap_kwargs)
    kwargs.pop("device", None)
    kwargs.pop("wechat_instance", None)
    kwargs.pop("navigate_to_live_search", None)
    kwargs.pop("resume_in_live_room", None)
    kwargs["device"] = device
    kwargs["wechat_instance"] = wechat_instance
    kwargs["navigate_to_live_search"] = navigate_to_live_search
    kwargs["resume_in_live_room"] = resume_in_live_room
    return bootstrap_appium_to_live_search(ui, **kwargs)


def send_live_comment_in_room(
    ui: WeChatLiveUIConfig,
    device: str,
    *,
    text: Optional[str] = None,
    comment_request: Optional[Any] = None,
    behavior_kind: str = "behavior_a",
) -> bool:
    """
    已在直播间内：点击聊天入口并发送弹幕（不走搜索进房流程）。

    ``text`` 优先；未传且提供 ``comment_request`` 时走 ``resolve_live_comment``。
    """
    from auto_engine_client.api.appium.automator import click

    if ui.live_chat_button is None:
        logger.warning("[bootstrap] live_chat_button 未配置，无法在直播间内发弹幕")
        return False

    click(*ui.apply_coordinate_jitter(ui.live_chat_button[0], ui.live_chat_button[1]))
    time.sleep(random.uniform(ui.appium_after_start_app_sleep_first_sec, ui.appium_after_start_app_sleep_end_sec))

    msg = (text or "").strip()
    if not msg and comment_request is not None:
        from wechat_channel_live.live_comment import resolve_live_comment

        result = resolve_live_comment(comment_request)
        if not result.skip and result.text:
            msg = result.text.strip()

    if not msg:
        logger.debug("[bootstrap] 直播间内发弹幕：无文案，仅打开聊天区")
        return False

    send_live_comment_text(ui, device, msg, behavior_kind=behavior_kind)
    logger.info("[bootstrap] 直播间内发弹幕 device=%s text=%r", device, msg)
    return True


def send_live_comment_text(
    ui: WeChatLiveUIConfig,
    device: str,
    text: str,
    *,
    behavior_kind: str = "behavior_a",
) -> None:
    """将文案灌入直播间并点击 ``live_message_send`` 发送（时间轴记此刻为弹幕发送）。"""
    from auto_engine_client.api.appium.automator import click
    from wechat_channel_live.timeline_daily import note_sent

    msg = (text or "").strip()
    if not msg:
        logger.debug("[bootstrap] 弹幕文案为空，跳过发送")
        return
    if ui.live_message_send is None:
        logger.warning("[bootstrap] live_message_send 未配置，无法发送弹幕")
        return
    subprocess.call(
        f"adb -s {device} shell am broadcast -a ADB_INPUT_TEXT --es msg {msg}",
        shell=True,
    )
    time.sleep(random.uniform(ui.appium_after_start_app_sleep_first_sec, ui.appium_after_start_app_sleep_end_sec))
    click(*ui.apply_coordinate_jitter(ui.live_message_send[0], ui.live_message_send[1]))
    note_sent(text=msg, behavior_kind=behavior_kind)


def enter_live_room_from_search(
    ui: WeChatLiveUIConfig,
    device: str,
    live_room_name: str,
    *,
    send_initial_message: bool = False,
    comment_request: Optional[Any] = None,
    first_speak_delay_sec: Optional[float] = None,
) -> None:
    """在直播搜索输入态下，按关键词搜索并进入直播间。"""
    from auto_engine_client.api.appium.automator import click

    room = (live_room_name or ui.live_room or "").strip()
    if not room:
        logger.warning("[bootstrap] 未配置直播间搜索词，跳过进房")
        return

    # click(*ui.apply_coordinate_jitter(ui.live_tab_search[0], ui.live_tab_search[1]))
    # time.sleep(random.uniform(ui.appium_after_start_app_sleep_first_sec, ui.appium_after_start_app_sleep_end_sec))
    # click(*ui.apply_coordinate_jitter(ui.live_tab_search_button[0], ui.live_tab_search_button[1]))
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
    from wechat_channel_live.timeline_daily import note_pool_enter

    note_pool_enter()
    time.sleep(random.uniform(ui.appium_after_start_app_sleep_first_sec, ui.appium_after_start_app_sleep_end_sec))
    click(*ui.apply_coordinate_jitter(ui.live_cancel_ads[0], ui.live_cancel_ads[1]))
    time.sleep(random.uniform(ui.appium_after_start_app_sleep_first_sec, ui.appium_after_start_app_sleep_end_sec))
    if first_speak_delay_sec is not None and first_speak_delay_sec > 0:
        logger.info(
            "[调度决策][时机] 进房后首次发言延迟 %.1fs",
            first_speak_delay_sec,
        )
        time.sleep(first_speak_delay_sec)
    if send_initial_message:
        req = comment_request
        if req is None:
            from wechat_channel_live.live_comment import LiveCommentRequest, LiveCommentScene

            rid = (live_room_name or ui.live_room or "unknown").strip()
            req = LiveCommentRequest(
                scene=LiveCommentScene.ON_ENTER_ROOM,
                room_id=rid,
                live_id=rid,
                account_id="",
                room_name=(live_room_name or "").strip(),
            )
        send_live_comment_in_room(ui, device, comment_request=req)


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
    send_initial_message: Optional[bool] = None,
) -> None:
    """
    等价于样例 ``main()`` 中 ``_load_sdk_env`` + ``ensure_appium_environment`` + ``init_appium`` + ``start_app`` 段。
    """
    from wechat_channel_live.scheduling_config import load_scheduling_config, resolve_send_initial_message

    ui = ui or _load_ui_from_scheduling_config(device)
    if send_initial_message is None:
        send_initial_message = resolve_send_initial_message(load_scheduling_config())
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




def click_exit_live_room_ui(
    ui: WeChatLiveUIConfig,
    *,
    account_id: str = "",
    room_id: str = "",
    device_id: str = "",
) -> Dict[str, Any]:
    """点击 ``live_room_outside_coordinate``（时间轴记此刻为退出直播间），不关闭 Appium。"""
    from auto_engine_client.api.appium.automator import click

    result: Dict[str, Any] = {"ok": True, "clicked": False}
    if ui.live_room_outside_coordinate is None:
        logger.warning("[调度决策][退场] live_room_outside_coordinate 未配置，跳过点击")
        return result
    x, y = ui.live_room_outside_coordinate
    click(*ui.apply_coordinate_jitter(x, y))
    from wechat_channel_live.timeline_daily import note_room_exit

    note_room_exit(
        account_id=account_id,
        room_id=room_id,
        device_id=device_id,
    )
    time.sleep(
        random.uniform(
            ui.appium_after_start_app_sleep_first_sec,
            ui.appium_after_start_app_sleep_end_sec,
        )
    )
    result["clicked"] = True
    logger.info("[调度决策][退场] 真机点击退出坐标 (%s, %s)", x, y)
    return result


def exit_live_room(
    ui: WeChatLiveUIConfig,
    *,
    account_id: str = "",
    room_id: str = "",
    device_id: str = "",
) -> Dict[str, Any]:
    """真机退场：点击 ``live_room_outside_coordinate`` 后关闭 Appium 会话。

    仅由退场调度（``exit_scheduler``）在计划到期时调用；RPA 收尾勿用此函数。
    调用前须已通过 ``bootstrap_appium_for_exit`` 建立会话（勿 ``start_app`` 重启微信）。
    """
    result = click_exit_live_room_ui(
        ui,
        account_id=account_id,
        room_id=room_id,
        device_id=device_id,
    )
    shutdown_appium_session()
    logger.info(
        "[调度决策][退场] 真机退场完成 ok=%s clicked=%s",
        result["ok"],
        result["clicked"],
    )
    return result


def shutdown_rpa_appium_session() -> None:
    """已弃用：RPA 周期内不再主动关闭 Appium；仅 ``exit_live_room`` 退场时关闭会话。"""
    logger.debug("[bootstrap] shutdown_rpa_appium_session 已弃用，跳过关闭")


def shutdown_appium_session() -> None:
    """关闭 Appium WebDriver 会话（仅退场调度 ``exit_live_room`` 使用）。"""
    ensure_desktop_sdk_on_path()
    from auto_engine_client.api.appium.automator import close as dc
    dc()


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
