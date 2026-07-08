# -*- coding: utf-8 -*-
"""
wechat_channel_live 本地脚本（微信分身跑通项目 demo）：

  # 【推荐】微信分身跑完整项目：Redis 监测 → 调度 → 真机 RPA（仅 wx_003 林总爱打牌）
  python -m wechat_channel_live.test --run-project
  python -m wechat_channel_live.test --run-project --execute-plan
  python -m wechat_channel_live.test --run-project --dry-run

  # 单设备主微信 ↔ 微信分身 调度切换测试（计划 / 真机切换 / 完整 RPA）
  python -m wechat_channel_live.test --schedule-switch-test
  python -m wechat_channel_live.test --schedule-switch-test --order round-trip

  # 【推荐】交替任务：主微信发完 → 分身接新任务 → 主微信再接任务
  python -m wechat_channel_live.test --schedule-handoff-test
  python -m wechat_channel_live.test --schedule-handoff-test --execute-handoff --room-name 某主播
  python -m wechat_channel_live.test --schedule-handoff-test --execute-handoff --pause

  # 微信分身完整进房 demo：adb 拉起分身 → 搜索进直播间 → 发弹幕 → 退场
  python -m wechat_channel_live.test --full-demo
  python -m wechat_channel_live.test --full-demo --room-name 某主播昵称 --message 测试弹幕
  python -m wechat_channel_live.test --full-demo --no-send --pause

  # 仅启动微信分身（附着 Appium，可选导航到直播搜索页）
  python -m wechat_channel_live.test --launch-wechat --instance clone
  python -m wechat_channel_live.test --instance clone --android-user 128 --navigate-live

  # 查看手机上已安装的微信相关包名
  python -m wechat_channel_live.test --list-wechat-packages

  # 一键注册（原逻辑）
  python -m wechat_channel_live.test --register --username 影子2号

默认分身账号 wx_003（林总爱打牌），设备 ADDK6R4B25004242，user 128。
devices[].wechat_ui 可选分身配置：
  clone_wechat_package / clone_main_launcher_activity / clone_android_user
"""

from __future__ import annotations

import argparse
import json
import logging
import re
import subprocess
import sys
import time
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any, Dict, List, Optional

_REPO_ROOT = Path(__file__).resolve().parents[1]
_SDK_ROOT = _REPO_ROOT / "DesktopClientSdk"
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))
if _SDK_ROOT.is_dir() and str(_SDK_ROOT) not in sys.path:
    sys.path.insert(0, str(_SDK_ROOT))

import requests

logger = logging.getLogger(__name__)

DEFAULT_WECHAT_PACKAGE = "com.tencent.mm"
DEFAULT_WECHAT_ACTIVITY = "com.tencent.mm.ui.LauncherUI"
DEFAULT_DEVICE = "ADDK6R4B25004242"
DEFAULT_MAIN_ACCOUNT = "wx_001"
DEFAULT_CLONE_ACCOUNT = "wx_003"
_DEMO_ARTIFACT_ROOT = _REPO_ROOT / "tests" / "wechat_channel_live_demo"
_CLONE_USER_NAME_HINTS = ("分身", "双开", "dual", "clone")


def _run_cmd(cmd: list[str], *, timeout: int = 30) -> subprocess.CompletedProcess[str]:
    """Windows 下 adb 输出可能含非 GBK 字符，统一按 utf-8 容错解码。"""
    return subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
        check=False,
    )


@dataclass(frozen=True)
class WeChatInstanceSpec:
    """主微信 / 分身 的启动参数。"""

    label: str
    wechat_package: str
    main_launcher_activity: str
    android_user: Optional[int] = None

    @property
    def is_clone(self) -> bool:
        return self.label != "main"


def register_new(username: str) -> dict:
    data = {
        "UserName": username,
        "NickName": "",
        "Password": "123456",
        "RegFrom": "3003",
        "RegIP": "172.16.7.5",
        "UserType": 0,
        "Sex": -1,
        "OSName": 8,
        "DownloadGroup": 88,
        "StatExtInfo": {
            "ChannelID": "1000001572",
            "PkgType": 100,
            "RecommenderID": "1000001572",
            "PfVersion": "5.9.0",
            "Sys": 6,
        },
        "MobileHardInfo": {
            "WifiID": "111111111111111",
            "SystemID": "111111111111111",
            "ImeiID": "111111111111111",
            "ImsiID": "111111111111111",
            "SimSerialNO": "111111111111111",
        },
    }
    headers = {"Content-Type": "application/json"}
    url_register = "http://sdk.tcy365.org:1505/register/register"
    res = requests.post(url_register, json=data, headers=headers, timeout=30)
    response = json.loads(res.text)
    print(res.text)
    return response


def _activity_component(app_package: str, app_activity: str) -> str:
    activity = (app_activity or DEFAULT_WECHAT_ACTIVITY).strip()
    if activity.startswith("."):
        return f"{app_package}/{activity}"
    if "/" in activity:
        return activity
    return f"{app_package}/{activity}"


def adb_list_wechat_packages(device_id: str) -> list[str]:
    result = _run_cmd(["adb", "-s", device_id, "shell", "pm", "list", "packages"])
    packages: list[str] = []
    for line in (result.stdout or "").splitlines():
        line = line.strip()
        if not line.startswith("package:"):
            continue
        pkg = line.split(":", 1)[1].strip()
        if pkg.startswith("com.tencent.mm"):
            packages.append(pkg)
    return sorted(set(packages))


def adb_list_android_users(device_id: str) -> list[str]:
    result = _run_cmd(["adb", "-s", device_id, "shell", "pm", "list", "users"])
    return [line.strip() for line in (result.stdout or "").splitlines() if line.strip()]


def adb_guess_clone_android_user(device_id: str) -> Optional[int]:
    """从 pm list users 推断分身 user id（优先「分身/双开」，排除无 shell 权限的平行空间 user）。"""
    candidates: list[tuple[int, int, str]] = []
    for line in adb_list_android_users(device_id):
        match = re.search(r"UserInfo\{(\d+):([^:}]+)", line)
        if not match:
            continue
        user_id = int(match.group(1))
        name = match.group(2).strip()
        if user_id == 0:
            continue
        if "分身" in name or "双开" in name:
            candidates.append((1, user_id, name))
        elif "dual" in name.lower() or "clone" in name.lower():
            candidates.append((2, user_id, name))
    if not candidates:
        return None
    candidates.sort(key=lambda item: (item[0], item[1]))
    _, user_id, name = candidates[0]
    logger.info("[demo] 自动识别分身 user=%s name=%s", user_id, name)
    return user_id


def adb_launch_wechat(
    device_id: str,
    spec: WeChatInstanceSpec,
    *,
    stop_before_launch: bool = True,
) -> None:
    if stop_before_launch:
        _run_cmd(["adb", "-s", device_id, "shell", "am", "force-stop", spec.wechat_package])
        if spec.is_clone and spec.wechat_package != DEFAULT_WECHAT_PACKAGE:
            _run_cmd(["adb", "-s", device_id, "shell", "am", "force-stop", DEFAULT_WECHAT_PACKAGE])

    component = _activity_component(spec.wechat_package, spec.main_launcher_activity)
    cmd = ["adb", "-s", device_id, "shell", "am", "start"]
    if spec.android_user is not None:
        cmd.extend(["--user", str(spec.android_user)])
    cmd.extend(["-n", component])

    result = _run_cmd(cmd)
    output = (result.stderr or result.stdout or "").strip()
    if result.returncode != 0 or "Error:" in output:
        raise RuntimeError(
            f"adb 启动微信失败 device={device_id} component={component} "
            f"user={spec.android_user} output={output}"
        )
    logger.info(
        "[demo] adb 已启动 %s package=%s user=%s component=%s",
        spec.label,
        spec.wechat_package,
        spec.android_user if spec.android_user is not None else "default",
        component,
    )


def _parse_optional_int(value: Any) -> Optional[int]:
    if value is None or value == "":
        return None
    return int(value)


def resolve_wechat_instance_spec(
    *,
    instance: str,
    ui,
    merged_wechat_ui: Dict[str, Any],
    device_id: str = "",
    wechat_package: str = "",
    wechat_activity: str = "",
    android_user: Optional[int] = None,
) -> WeChatInstanceSpec:
    label = (instance or "main").strip().lower()
    if label not in ("main", "clone"):
        raise ValueError(f"不支持的 --instance={instance!r}，请使用 main 或 clone")

    if label == "main":
        pkg = (wechat_package or ui.wechat_package or DEFAULT_WECHAT_PACKAGE).strip()
        activity = (wechat_activity or ui.main_launcher_activity or DEFAULT_WECHAT_ACTIVITY).strip()
        user = android_user
        return WeChatInstanceSpec(label="main", wechat_package=pkg, main_launcher_activity=activity, android_user=user)

    clone_pkg = (
        wechat_package
        or str(merged_wechat_ui.get("clone_wechat_package") or "").strip()
        or ui.wechat_package
    )
    clone_activity = (
        wechat_activity
        or str(merged_wechat_ui.get("clone_main_launcher_activity") or "").strip()
        or ui.main_launcher_activity
        or DEFAULT_WECHAT_ACTIVITY
    )
    clone_user = android_user
    if clone_user is None:
        clone_user = _parse_optional_int(merged_wechat_ui.get("clone_android_user"))
    if clone_user is None and device_id:
        clone_user = adb_guess_clone_android_user(device_id)

    if clone_pkg == DEFAULT_WECHAT_PACKAGE and clone_user is None:
        hint = ""
        if device_id:
            users = adb_list_android_users(device_id)
            hint = f" 当前设备 users: {users}"
        raise ValueError(
            "启动微信分身需要至少指定其一："
            "--wechat-package（改包名分身）、"
            "--android-user（系统双开 user id，本机可试 128），"
            "或在 devices[].wechat_ui 配置 clone_wechat_package / clone_android_user。"
            f"{hint}"
        )

    return WeChatInstanceSpec(
        label="clone",
        wechat_package=clone_pkg,
        main_launcher_activity=clone_activity,
        android_user=clone_user,
    )


def demo_launch_wechat(
    *,
    device_index: int = 0,
    instance: str = "main",
    wechat_package: str = "",
    wechat_activity: str = "",
    android_user: Optional[int] = None,
    navigate_to_live_search: bool = False,
    hold_sec: int = 30,
    save_artifacts: bool = True,
    adb_first: bool = True,
) -> str:
    """
    使用项目现有 Appium 流程启动微信或微信分身。

    - main：与 wechat_appium_smoke 一致，Appium start_app
    - clone：优先 adb am start（支持 --android-user），再附着 Appium 会话
    """
    from auto_engine_client.api.appium.automator import get_page

    from wechat_channel_live.rpa.appium_bootstrap import (
        bootstrap_appium_to_live_search,
        dump_and_snapshot,
        shutdown_appium_session,
    )
    from wechat_channel_live.scheduling_config import (
        build_rpa_concurrency_config,
        build_wechat_live_ui,
        load_scheduling_config,
        merge_wechat_ui_raw,
        require_devices,
        resolve_appium_connect_kwargs,
    )

    cfg = load_scheduling_config()
    devices = require_devices(cfg)
    if device_index < 0 or device_index >= len(devices):
        raise IndexError(f"device-index={device_index} 超出 devices 范围 (0..{len(devices) - 1})")

    device = devices[device_index]
    ui = build_wechat_live_ui(cfg, device)
    merged_ui = merge_wechat_ui_raw(cfg, device)
    spec = resolve_wechat_instance_spec(
        instance=instance,
        ui=ui,
        merged_wechat_ui=merged_ui,
        device_id=device.device_id,
        wechat_package=wechat_package,
        wechat_activity=wechat_activity,
        android_user=android_user,
    )
    ui = replace(
        ui,
        wechat_package=spec.wechat_package,
        main_launcher_activity=spec.main_launcher_activity,
    )

    rpa_cfg = build_rpa_concurrency_config(cfg)
    connect = resolve_appium_connect_kwargs(
        device,
        index=device_index,
        rpa_cfg=rpa_cfg,
        concurrent=rpa_cfg.concurrent_devices,
    )

    logger.info(
        "[demo] 启动%s device=%s package=%s activity=%s android_user=%s appium=%s:%s navigate=%s",
        "微信分身" if spec.is_clone else "主微信",
        device.device_id,
        spec.wechat_package,
        spec.main_launcher_activity,
        spec.android_user if spec.android_user is not None else "default",
        connect["host"],
        connect["port"],
        navigate_to_live_search,
    )

    resume_after_adb = False
    if adb_first and spec.is_clone:
        adb_launch_wechat(device.device_id, spec)
        time.sleep(2.0)
        resume_after_adb = True

    resolved_device = bootstrap_appium_to_live_search(
        ui,
        host=connect["host"],
        port=connect["port"],
        device=connect["device"],
        system_port=connect["system_port"],
        extra_caps=connect.get("extra_caps"),
        auto_start_server=connect.get("auto_start_server", True),
        check_plugin=connect.get("check_plugin", False),
        navigate_to_live_search=navigate_to_live_search,
        resume_in_live_room=resume_after_adb,
    )

    if resume_after_adb and not navigate_to_live_search:
        logger.info("[demo] 分身已通过 adb 拉起，Appium 仅附着会话（未再次 start_app）")

    activity = get_page() or "(empty)"
    logger.info(
        "[demo] %s 已启动 device=%s current_activity=%s",
        "微信分身" if spec.is_clone else "主微信",
        resolved_device,
        activity,
    )

    artifacts: dict = {}
    if save_artifacts:
        repo = Path(__file__).resolve().parents[1]
        folder = f"{resolved_device.replace(':', '_')}_{spec.label}"
        out_dir = repo / "tests" / "wechat_channel_live_demo" / folder
        out_dir.mkdir(parents=True, exist_ok=True)
        prefix = f"launch_wechat_{spec.label}"
        artifacts = dump_and_snapshot(out_dir, prefix=prefix)
        report_path = out_dir / f"{prefix}_report.json"
        report = {
            "ok": True,
            "instance": spec.label,
            "device_id": resolved_device,
            "wechat_package": spec.wechat_package,
            "main_launcher_activity": spec.main_launcher_activity,
            "android_user": spec.android_user,
            "current_activity": activity,
            "navigate_to_live_search": navigate_to_live_search,
            "adb_first": adb_first and spec.is_clone,
            "artifacts": artifacts,
        }
        report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        logger.info("[demo] 截图/层级已保存 dir=%s", out_dir)

    if hold_sec > 0:
        logger.info("[demo] 保持会话 %ss，便于肉眼确认界面 ...", hold_sec)
        time.sleep(hold_sec)

    shutdown_appium_session()
    logger.info("[demo] Appium 会话已关闭")
    return resolved_device


def _demo_cfg_for_single_account(cfg, account_id: str):
    """仅保留指定账号及其设备，供分身项目 demo 使用。"""
    from dataclasses import replace

    from wechat_channel_live.scheduling_config import (
        device_for_account,
        find_account,
    )
    from wechat_channel_live.wechat_identity import WECHAT_IDENTITY_CLONE

    account = find_account(cfg, account_id)
    if account is None:
        raise ValueError(f"scheduling_config 中未找到账号 {account_id!r}")
    if account.wechat_identity != WECHAT_IDENTITY_CLONE:
        logger.warning(
            "[demo] 账号 %s wechat_identity=%s，非 clone，仍将按配置执行",
            account_id,
            account.wechat_identity,
        )

    device_id = (account.device_id or device_for_account(cfg, account_id) or "").strip()
    if not device_id:
        raise ValueError(f"账号 {account_id} 未绑定 device_id")

    new_accounts = []
    for item in cfg.accounts:
        if item.account_id == account_id:
            new_accounts.append(replace(item, enabled=True))
        else:
            new_accounts.append(replace(item, enabled=False))

    new_devices = []
    for dev in cfg.devices:
        if dev.device_id == device_id:
            new_devices.append(
                replace(dev, enabled=True, account_ids=[account_id])
            )
        else:
            new_devices.append(replace(dev, enabled=False))

    filtered = replace(cfg, accounts=new_accounts, devices=new_devices)
    logger.info(
        "[demo][project] 单账号模式 account=%s device=%s identity=%s",
        account_id,
        device_id,
        account.wechat_identity,
    )
    return filtered, account, device_id


def _resolve_demo_room_target(cfg, device, account_id: str, *, live_id: str = "", room_name: str = ""):
    """从 CLI 或 Redis 解析进房目标。"""
    from dataclasses import dataclass

    @dataclass(frozen=True)
    class _Target:
        live_id: str
        room_id: str
        search_name: str
        account_id: str

    search_name = (room_name or "").strip()
    if search_name:
        rid = (live_id or search_name).strip()
        return _Target(rid, rid, search_name, account_id)

    from wechat_channel_live.collector_auto_live_redis import (
        fetch_live_rooms_from_redis,
        parse_auto_live_redis_config,
    )

    auto_cfg = parse_auto_live_redis_config(cfg.auto_live or {})
    rooms = fetch_live_rooms_from_redis(auto_cfg)
    if not rooms:
        raise RuntimeError(
            "Redis 无在线直播间，且未指定 --room-name。"
            "示例: python -m wechat_channel_live.test --full-demo --room-name 主播昵称"
        )

    room = next((r for r in rooms if r.live_id == live_id), None) if live_id else rooms[0]
    if room is None:
        raise RuntimeError(f"Redis 中未找到 live_id={live_id}")

    name = (room.live_room_name or "").strip()
    if not name:
        raise RuntimeError(f"直播间 live_id={room.live_id} 无可用搜索词")
    logger.info(
        "[demo] 目标直播间 live_id=%s room_id=%s 搜索词=%r account=%s",
        room.live_id,
        room.room_id,
        name,
        account_id,
    )
    return _Target(
        room.live_id,
        room.room_id or room.live_id,
        name,
        account_id,
    )


def _resolve_demo_comment_text(target, cfg, *, message: str = "") -> str:
    fixed = (message or "").strip()
    if fixed:
        return fixed

    from wechat_channel_live.live_comment import (
        LiveCommentRequest,
        LiveCommentScene,
        resolve_live_comment,
    )

    result = resolve_live_comment(
        LiveCommentRequest(
            scene=LiveCommentScene.ON_ENTER_ROOM,
            room_id=target.room_id,
            live_id=target.live_id,
            account_id=target.account_id,
            room_name=target.search_name,
            auto_live_raw=cfg.auto_live or {},
        )
    )
    if result.skip or not result.text:
        raise RuntimeError(f"未获取到弹幕文案（tag={result.tag}），请用 --message 指定")
    logger.info("[demo] 弹幕文案 tag=%s text=%r", result.tag, result.text)
    return result.text.strip()


def _maybe_pause_demo(pause: bool, *, stage: str) -> None:
    if not pause:
        return
    logger.info("[demo] %s — 按 Enter 继续，Ctrl+C 退出", stage)
    try:
        input()
    except KeyboardInterrupt:
        raise SystemExit(130)


def demo_clone_full_flow(
    *,
    account_id: str = DEFAULT_CLONE_ACCOUNT,
    config_path: str = "",
    live_id: str = "",
    room_name: str = "",
    message: str = "",
    send_message: bool = True,
    pause: bool = False,
    android_user: Optional[int] = None,
) -> str:
    """
    微信分身完整 demo：adb 拉起分身 → Appium 导航 → 搜索进房 → 发弹幕 → 退场。

    使用 scheduling_config 中账号的 wechat_identity / wechat_android_user。
    """
    from wechat_channel_live.rpa.appium_bootstrap import (
        bootstrap_appium_to_live_search,
        enter_live_room_from_search,
        exit_live_room,
        send_live_comment_in_room,
        shutdown_appium_session,
    )
    from wechat_channel_live.scheduling_config import (
        build_wechat_live_ui,
        find_device,
        load_scheduling_config,
        resolve_appium_connect_kwargs,
        with_live_room_search,
    )
    from wechat_channel_live.wechat_identity import (
        apply_instance_to_ui,
        resolve_account_wechat_instance,
    )

    cfg, account, device_id = _demo_cfg_for_single_account(
        load_scheduling_config(config_path or None),
        account_id,
    )
    device = find_device(cfg, device_id)
    if device is None:
        raise RuntimeError(f"未找到设备 {device_id}")

    ui = build_wechat_live_ui(cfg, device)
    spec = resolve_account_wechat_instance(
        account,
        cfg,
        device,
        ui,
        device_id=device_id,
    )
    if android_user is not None:
        spec = replace(spec, android_user=int(android_user))
    ui = apply_instance_to_ui(ui, spec)

    target = _resolve_demo_room_target(
        cfg,
        device,
        account_id,
        live_id=live_id,
        room_name=room_name,
    )
    connect = resolve_appium_connect_kwargs(device)

    logger.info(
        "[demo][full] 微信分身进房 account=%s (%s) device=%s %s",
        account_id,
        account.display_nickname,
        device_id,
        spec.to_log_label(),
    )

    serial = bootstrap_appium_to_live_search(
        ui,
        host=connect["host"],
        port=connect["port"],
        device=device.device_id,
        system_port=connect["system_port"],
        extra_caps=connect.get("extra_caps"),
        auto_start_server=connect.get("auto_start_server", True),
        check_plugin=connect.get("check_plugin", False),
        navigate_to_live_search=True,
        wechat_instance=spec,
    )
    _maybe_pause_demo(pause, stage="已到直播搜索页（微信分身）")

    assignment_ui = with_live_room_search(ui, target.search_name)
    logger.info("[demo][full] 搜索并进房 search_name=%r", target.search_name)
    enter_live_room_from_search(
        assignment_ui,
        serial,
        target.search_name,
        send_initial_message=False,
    )
    _maybe_pause_demo(pause, stage="已进入直播间（微信分身）")

    if send_message:
        text = _resolve_demo_comment_text(target, cfg, message=message)
        ok = send_live_comment_in_room(assignment_ui, serial, text=text)
        if not ok:
            raise RuntimeError("发弹幕失败，请检查 live_chat_button / live_message_send 坐标")
        logger.info("[demo][full] 弹幕已发送 text=%r", text)
        _maybe_pause_demo(pause, stage="弹幕已发送")
    else:
        logger.info("[demo][full] --no-send：已进房，跳过发弹幕")

    exit_result = exit_live_room(assignment_ui)
    logger.info(
        "[demo][full] 退场 ok=%s clicked=%s",
        exit_result.get("ok"),
        exit_result.get("clicked"),
    )
    shutdown_appium_session()
    return serial


def demo_run_project(
    *,
    account_id: str = DEFAULT_CLONE_ACCOUNT,
    config_path: str = "",
    execute_plan: bool = False,
    dry_run: bool = False,
    artifact_dir: str = "",
) -> dict:
    """
    微信分身跑完整项目：Redis 监测 → 调度 → 真机 RPA（仅指定分身账号）。

    等价于 main.py 单轮流程，但配置收窄为单个 clone 账号。
    """
    from wechat_channel_live.scheduling_config import load_scheduling_config

    cfg = load_scheduling_config(config_path or None)
    filtered, account, device_id = _demo_cfg_for_single_account(cfg, account_id)

    out = (
        Path(artifact_dir).expanduser()
        if artifact_dir
        else _DEMO_ARTIFACT_ROOT / f"clone_project_{account_id}"
    )
    out.mkdir(parents=True, exist_ok=True)

    logger.info(
        "[demo][project] 开始 account=%s (%s) device=%s dry_run=%s execute_plan=%s out=%s",
        account_id,
        account.display_nickname,
        device_id,
        dry_run,
        execute_plan,
        out,
    )

    if dry_run:
        from wechat_channel_live.scheduler_runner import run_logic_only

        run_logic_only(filtered)
        report = {"dry_run": True, "account_id": account_id, "device_id": device_id}
        (out / "dry_run_report.json").write_text(
            json.dumps(report, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        logger.info("[demo][project] dry-run 完成，报告 %s", out / "dry_run_report.json")
        return report

    from wechat_channel_live.main import run_rpa_and_scheduling

    report = run_rpa_and_scheduling(
        filtered,
        out,
        execute_plan=execute_plan,
        config_path=config_path,
    )
    logger.info("[demo][project] 完成，报告 %s", out / "scheduling_report.json")
    return report


def _demo_cfg_for_identity_switch_test(
    cfg,
    *,
    device_id: str = DEFAULT_DEVICE,
    main_account_id: str = DEFAULT_MAIN_ACCOUNT,
    clone_account_id: str = DEFAULT_CLONE_ACCOUNT,
):
    """单设备双账号（主微信 + 分身）测试配置。"""
    from dataclasses import replace

    from wechat_channel_live.scheduling_config import find_account
    from wechat_channel_live.wechat_identity import WECHAT_IDENTITY_CLONE, WECHAT_IDENTITY_MAIN

    keep_ids = {main_account_id, clone_account_id}
    main_acc = find_account(cfg, main_account_id)
    clone_acc = find_account(cfg, clone_account_id)
    if main_acc is None:
        raise ValueError(f"未找到主微信账号 {main_account_id!r}")
    if clone_acc is None:
        raise ValueError(f"未找到分身账号 {clone_account_id!r}")
    if main_acc.wechat_identity != WECHAT_IDENTITY_MAIN:
        raise ValueError(
            f"账号 {main_account_id} 应为 wechat_identity=main，实际={main_acc.wechat_identity!r}"
        )
    if clone_acc.wechat_identity != WECHAT_IDENTITY_CLONE:
        raise ValueError(
            f"账号 {clone_account_id} 应为 wechat_identity=clone，实际={clone_acc.wechat_identity!r}"
        )

    new_accounts = []
    for item in cfg.accounts:
        if item.account_id in keep_ids:
            new_accounts.append(replace(item, enabled=True))
        else:
            new_accounts.append(replace(item, enabled=False))

    account_order = [main_account_id, clone_account_id]
    new_devices = []
    for dev in cfg.devices:
        if dev.device_id == device_id:
            new_devices.append(
                replace(dev, enabled=True, account_ids=account_order)
            )
        else:
            new_devices.append(replace(dev, enabled=False))

    filtered = replace(cfg, accounts=new_accounts, devices=new_devices)
    logger.info(
        "[demo][switch] 单设备双账号 device=%s main=%s (%s) clone=%s (%s)",
        device_id,
        main_account_id,
        main_acc.display_nickname,
        clone_account_id,
        clone_acc.display_nickname,
    )
    return filtered, main_acc, clone_acc, device_id


def _assignment_order_for_switch_test(
    *,
    main_account_id: str,
    clone_account_id: str,
    order: str,
) -> List[str]:
    mode = (order or "main-first").strip().lower()
    if mode == "main-first":
        return [main_account_id, clone_account_id]
    if mode == "clone-first":
        return [clone_account_id, main_account_id]
    if mode == "round-trip":
        return [main_account_id, clone_account_id, main_account_id]
    raise ValueError(f"不支持的 --order={order!r}，可选 main-first / clone-first / round-trip")


def _build_switch_test_assignments(
    *,
    account_ids: List[str],
    room_id: str,
    room_name: str,
    demand_score: float = 100.0,
    participation_prob: float = 1.0,
) -> List[Dict[str, Any]]:
    assignments: List[Dict[str, Any]] = []
    for account_id in account_ids:
        assignments.append(
            {
                "account_id": account_id,
                "room_id": room_id,
                "room_name": room_name,
                "room_demand_score": float(demand_score),
                "participation_prob": float(participation_prob),
                "continuation": False,
            }
        )
    return assignments


def plan_identity_switch_schedule(
    cfg,
    device,
    assignments: List[Dict[str, Any]],
) -> dict:
    """解析分配序列中的微信身份，并标注主微信 ↔ 分身切换点。"""
    from wechat_channel_live.scheduling_config import build_wechat_live_ui, find_account
    from wechat_channel_live.wechat_identity import resolve_account_wechat_instance

    ui = build_wechat_live_ui(cfg, device)
    steps: List[dict] = []
    switch_events: List[dict] = []
    previous = None

    for index, item in enumerate(assignments):
        account_id = item["account_id"]
        account = find_account(cfg, account_id)
        spec = resolve_account_wechat_instance(
            account,
            cfg,
            device,
            ui,
            device_id=device.device_id,
        )
        step = {
            "index": index,
            "account_id": account_id,
            "nickname": getattr(account, "display_nickname", "") if account else "",
            "room_id": item.get("room_id"),
            "room_name": item.get("room_name"),
            "wechat_identity": spec.identity,
            "wechat_instance": spec.to_log_label(),
            "needs_identity_switch": previous is not None and not previous.matches(spec),
        }
        if step["needs_identity_switch"] and previous is not None:
            switch_events.append(
                {
                    "after_assignment_index": index - 1,
                    "before_account_id": assignments[index - 1]["account_id"],
                    "after_account_id": account_id,
                    "from": previous.to_log_label(),
                    "to": spec.to_log_label(),
                }
            )
        steps.append(step)
        previous = spec

    report = {
        "device_id": device.device_id,
        "device_account_ids": list(device.account_ids),
        "assignment_count": len(assignments),
        "identity_switch_count": len(switch_events),
        "assignments": assignments,
        "identity_steps": steps,
        "identity_switches": switch_events,
    }
    for event in switch_events:
        logger.info(
            "[demo][switch][plan] #%d %s -> %s (%s -> %s)",
            event["after_assignment_index"] + 1,
            event["before_account_id"],
            event["after_account_id"],
            event["from"],
            event["to"],
        )
    return report


def execute_identity_switch_bootstrap(
    cfg,
    device,
    assignments: List[Dict[str, Any]],
    *,
    navigate_to_live_search: bool = False,
    hold_sec: float = 2.0,
) -> dict:
    """真机执行分配序列上的微信身份 bootstrap / 切换（不进房、不发弹幕）。"""
    from wechat_channel_live.rpa.appium_bootstrap import (
        bootstrap_appium_to_live_search,
        shutdown_appium_session,
        switch_wechat_instance_and_bootstrap,
    )
    from wechat_channel_live.scheduling_config import (
        build_rpa_concurrency_config,
        build_wechat_live_ui,
        resolve_appium_connect_kwargs,
    )
    from wechat_channel_live.wechat_identity import (
        apply_instance_to_ui,
        resolve_account_wechat_instance_by_id,
    )

    ui = build_wechat_live_ui(cfg, device)
    rpa_cfg = build_rpa_concurrency_config(cfg)
    connect = resolve_appium_connect_kwargs(
        device,
        index=0,
        rpa_cfg=rpa_cfg,
        concurrent=False,
    )
    bootstrap_kwargs = {
        "host": connect["host"],
        "port": connect["port"],
        "device": device.device_id,
        "system_port": connect["system_port"],
        "extra_caps": connect.get("extra_caps"),
        "auto_start_server": connect.get("auto_start_server", True),
        "check_plugin": connect.get("check_plugin", False),
    }

    executions: List[dict] = []
    active_instance = None
    resolved_device = device.device_id

    try:
        for index, item in enumerate(assignments):
            account_id = item["account_id"]
            spec = resolve_account_wechat_instance_by_id(
                cfg, device, ui, account_id
            )
            switched = active_instance is not None and not active_instance.matches(spec)
            if active_instance is None:
                ui = apply_instance_to_ui(ui, spec)
                resolved_device = bootstrap_appium_to_live_search(
                    ui,
                    navigate_to_live_search=navigate_to_live_search,
                    wechat_instance=spec,
                    **bootstrap_kwargs,
                )
                action = "bootstrap"
            elif switched:
                resolved_device = switch_wechat_instance_and_bootstrap(
                    ui,
                    device=resolved_device,
                    wechat_instance=spec,
                    navigate_to_live_search=navigate_to_live_search,
                    resume_in_live_room=False,
                    **{
                        k: v
                        for k, v in bootstrap_kwargs.items()
                        if k != "device"
                    },
                )
                ui = apply_instance_to_ui(ui, spec)
                action = "switch"
            else:
                action = "keep"

            active_instance = spec
            executions.append(
                {
                    "index": index,
                    "account_id": account_id,
                    "action": action,
                    "wechat_instance": spec.to_log_label(),
                    "navigate_to_live_search": navigate_to_live_search,
                }
            )
            logger.info(
                "[demo][switch][exec] #%d account=%s action=%s %s",
                index,
                account_id,
                action,
                spec.to_log_label(),
            )
            if hold_sec > 0:
                time.sleep(hold_sec)
    finally:
        shutdown_appium_session()

    return {
        "device_id": device.device_id,
        "executions": executions,
        "switch_count": sum(1 for x in executions if x["action"] == "switch"),
    }


def demo_schedule_identity_switch(
    *,
    config_path: str = "",
    device_id: str = DEFAULT_DEVICE,
    main_account_id: str = DEFAULT_MAIN_ACCOUNT,
    clone_account_id: str = DEFAULT_CLONE_ACCOUNT,
    order: str = "main-first",
    room_name: str = "",
    live_id: str = "",
    execute_switch: bool = False,
    execute_plan: bool = False,
    navigate_live: bool = False,
    hold_sec: float = 2.0,
    artifact_dir: str = "",
) -> dict:
    """
    单设备测试调度：同一轮分配中主微信与微信分身切换。

    - 默认：仅输出调度计划（身份解析 + 切换点）
    - --execute-switch：真机按顺序 bootstrap / switch（不进房）
    - --execute-plan：走 device_runner 完整 RPA（含进房与行为）
    """
    from wechat_channel_live.scheduling_config import (
        build_rpa_concurrency_config,
        find_device,
        load_scheduling_config,
    )
    from wechat_channel_live.rpa.device_runner import _run_rpa_on_device_impl
    from wechat_channel_live.scheduler_runner import build_behavior_engines, build_account_pool

    cfg = load_scheduling_config(config_path or None)
    filtered, _, _, resolved_device_id = _demo_cfg_for_identity_switch_test(
        cfg,
        device_id=device_id,
        main_account_id=main_account_id,
        clone_account_id=clone_account_id,
    )
    device = find_device(filtered, resolved_device_id)
    if device is None:
        raise RuntimeError(f"未找到设备 {resolved_device_id}")

    account_ids = _assignment_order_for_switch_test(
        main_account_id=main_account_id,
        clone_account_id=clone_account_id,
        order=order,
    )
    room = _resolve_demo_room_target(
        filtered,
        device,
        account_ids[0],
        live_id=live_id,
        room_name=room_name or "switch_test_room",
    )
    assignments = _build_switch_test_assignments(
        account_ids=account_ids,
        room_id=room.room_id,
        room_name=room.search_name,
    )

    out = (
        Path(artifact_dir).expanduser()
        if artifact_dir
        else _DEMO_ARTIFACT_ROOT / "identity_switch_schedule"
    )
    out.mkdir(parents=True, exist_ok=True)

    plan = plan_identity_switch_schedule(filtered, device, assignments)
    plan["order"] = order
    plan["main_account_id"] = main_account_id
    plan["clone_account_id"] = clone_account_id
    plan["mode"] = (
        "execute_plan"
        if execute_plan
        else ("execute_switch" if execute_switch else "plan_only")
    )
    plan_path = out / "identity_switch_plan.json"
    plan_path.write_text(json.dumps(plan, ensure_ascii=False, indent=2), encoding="utf-8")
    logger.info(
        "[demo][switch] 计划已写入 %s（分配=%d 切换=%d）",
        plan_path,
        plan["assignment_count"],
        plan["identity_switch_count"],
    )

    if execute_switch:
        exec_report = execute_identity_switch_bootstrap(
            filtered,
            device,
            assignments,
            navigate_to_live_search=navigate_live,
            hold_sec=hold_sec,
        )
        exec_path = out / "identity_switch_exec.json"
        exec_path.write_text(json.dumps(exec_report, ensure_ascii=False, indent=2), encoding="utf-8")
        plan["execution"] = exec_report
        logger.info("[demo][switch] 真机切换完成 switch_count=%d 报告=%s", exec_report["switch_count"], exec_path)
        return plan

    if execute_plan:
        pool = build_account_pool(filtered)
        strategy_cfg = None
        try:
            from wechat_channel_live.scheduler_runner import _load_strategy_config

            strategy_cfg = _load_strategy_config(filtered)
        except Exception:
            pass
        a_engine, b_engine, c_engine, *_ = build_behavior_engines(filtered, strategy_cfg)
        room_scores = {room.room_id: 100.0}
        rpa_cfg = build_rpa_concurrency_config(filtered)
        rpa_cfg = replace(rpa_cfg, concurrent_devices=False)
        device_report = _run_rpa_on_device_impl(
            device,
            filtered,
            assignments,
            room_scores,
            out,
            execute_plan=True,
            rpa_cfg=rpa_cfg,
            engine=a_engine,
            b_engine=b_engine,
            c_engine=c_engine,
            pool=pool,
            appium_auto_start_server=True,
        )
        rpa_path = out / "identity_switch_rpa_report.json"
        rpa_path.write_text(json.dumps(device_report, ensure_ascii=False, indent=2), encoding="utf-8")
        plan["rpa_report"] = device_report
        logger.info("[demo][switch] 完整 RPA 完成 报告=%s", rpa_path)
        return plan

    return plan


def _build_handoff_task_sequence(
    *,
    main_account_id: str,
    clone_account_id: str,
    main_nickname: str,
    clone_nickname: str,
    room_id: str,
    room_name: str,
    message_main: str,
    message_clone: str,
    message_main_again: str,
) -> List[Dict[str, Any]]:
    """三阶段交替任务：主微信完成 → 分身新任务 → 主微信新任务。"""
    return [
        {
            "phase": 1,
            "task_id": "T1",
            "title": "主微信执行首发任务并发送消息",
            "trigger": "调度器首轮分配",
            "account_id": main_account_id,
            "nickname": main_nickname,
            "wechat_role": "主微信",
            "room_id": room_id,
            "room_name": room_name,
            "message": message_main,
            "identity_switch_before": False,
            "expected_action": "bootstrap → 进房 → 发弹幕 → 任务完成",
        },
        {
            "phase": 2,
            "task_id": "T2",
            "title": "新任务进入，微信分身接手",
            "trigger": f"T1（{main_nickname}）发完消息后，调度器分配新任务",
            "account_id": clone_account_id,
            "nickname": clone_nickname,
            "wechat_role": "微信分身",
            "room_id": room_id,
            "room_name": room_name,
            "message": message_clone,
            "identity_switch_before": True,
            "expected_action": "切换分身 → 进房 → 发弹幕 → 任务完成",
        },
        {
            "phase": 3,
            "task_id": "T3",
            "title": "新任务进入，主微信再次接手",
            "trigger": f"T2（{clone_nickname}）完成后，调度器再次分配给主微信",
            "account_id": main_account_id,
            "nickname": main_nickname,
            "wechat_role": "主微信",
            "room_id": room_id,
            "room_name": room_name,
            "message": message_main_again,
            "identity_switch_before": True,
            "expected_action": "切换主微信 → 进房 → 发弹幕 → 任务完成",
        },
    ]


def _enrich_handoff_plan(cfg, device, tasks: List[Dict[str, Any]]) -> dict:
    from wechat_channel_live.scheduling_config import build_wechat_live_ui, find_account
    from wechat_channel_live.wechat_identity import resolve_account_wechat_instance

    ui = build_wechat_live_ui(cfg, device)
    timeline: List[dict] = []
    switches: List[dict] = []
    previous_spec = None

    for task in tasks:
        account = find_account(cfg, task["account_id"])
        spec = resolve_account_wechat_instance(
            account,
            cfg,
            device,
            ui,
            device_id=device.device_id,
        )
        needs_switch = bool(task.get("identity_switch_before")) and (
            previous_spec is not None and not previous_spec.matches(spec)
        )
        entry = {
            **task,
            "wechat_identity": spec.identity,
            "wechat_instance": spec.to_log_label(),
            "needs_identity_switch": needs_switch,
        }
        if needs_switch and previous_spec is not None:
            switch = {
                "after_phase": task["phase"] - 1,
                "before_task_id": f"T{task['phase'] - 1}",
                "after_task_id": task["task_id"],
                "from_account": tasks[task["phase"] - 2]["account_id"],
                "to_account": task["account_id"],
                "from": previous_spec.to_log_label(),
                "to": spec.to_log_label(),
            }
            switches.append(switch)
            entry["identity_switch"] = switch
        timeline.append(entry)
        previous_spec = spec

    return {
        "scenario": "main_send_then_clone_then_main",
        "device_id": device.device_id,
        "task_count": len(tasks),
        "identity_switch_count": len(switches),
        "task_timeline": timeline,
        "identity_switches": switches,
    }


def _log_handoff_timeline(plan: dict) -> None:
    logger.info("[demo][handoff] ========== 交替任务时间线 ==========")
    for task in plan.get("task_timeline", []):
        logger.info(
            "[demo][handoff] 阶段 %s %s | %s (%s) | 触发: %s",
            task.get("phase"),
            task.get("task_id"),
            task.get("title"),
            task.get("wechat_role"),
            task.get("trigger"),
        )
        logger.info(
            "[demo][handoff]   账号=%s 身份=%s 弹幕=%r 步骤=%s",
            task.get("account_id"),
            task.get("wechat_instance"),
            task.get("message"),
            task.get("expected_action"),
        )
        if task.get("needs_identity_switch"):
            sw = task.get("identity_switch") or {}
            logger.info(
                "[demo][handoff]   >>> 身份切换: %s -> %s",
                sw.get("from"),
                sw.get("to"),
            )
    logger.info("[demo][handoff] =====================================")


def execute_handoff_tasks(
    cfg,
    device,
    tasks: List[Dict[str, Any]],
    *,
    pause: bool = False,
    exit_between_tasks: bool = True,
) -> dict:
    """按三阶段交替执行任务：每阶段进房发弹幕，阶段间切换微信身份。"""
    from wechat_channel_live.rpa.appium_bootstrap import (
        bootstrap_appium_to_live_search,
        enter_live_room_from_search,
        exit_live_room,
        send_live_comment_in_room,
        shutdown_appium_session,
        switch_wechat_instance_and_bootstrap,
    )
    from wechat_channel_live.scheduling_config import (
        build_rpa_concurrency_config,
        build_wechat_live_ui,
        resolve_appium_connect_kwargs,
        with_live_room_search,
    )
    from wechat_channel_live.wechat_identity import (
        apply_instance_to_ui,
        resolve_account_wechat_instance_by_id,
    )

    ui = build_wechat_live_ui(cfg, device)
    rpa_cfg = build_rpa_concurrency_config(cfg)
    connect = resolve_appium_connect_kwargs(device, index=0, rpa_cfg=rpa_cfg, concurrent=False)
    bootstrap_kwargs = {
        "host": connect["host"],
        "port": connect["port"],
        "device": device.device_id,
        "system_port": connect["system_port"],
        "extra_caps": connect.get("extra_caps"),
        "auto_start_server": connect.get("auto_start_server", True),
        "check_plugin": connect.get("check_plugin", False),
    }

    results: List[dict] = []
    active_instance = None
    resolved_device = device.device_id

    try:
        for task in tasks:
            phase = int(task["phase"])
            account_id = str(task["account_id"])
            search_name = str(task["room_name"])
            message = str(task.get("message") or "").strip()
            spec = resolve_account_wechat_instance_by_id(cfg, device, ui, account_id)

            logger.info(
                "[demo][handoff][exec] ===== 阶段 %s %s 开始: %s (%s) =====",
                phase,
                task.get("task_id"),
                task.get("title"),
                task.get("wechat_role"),
            )
            _maybe_pause_demo(pause, stage=f"阶段 {phase} 即将开始：{task.get('title')}")

            if active_instance is None:
                ui = apply_instance_to_ui(ui, spec)
                resolved_device = bootstrap_appium_to_live_search(
                    ui,
                    navigate_to_live_search=True,
                    wechat_instance=spec,
                    **bootstrap_kwargs,
                )
                action = "bootstrap"
            elif not active_instance.matches(spec):
                logger.info(
                    "[demo][handoff][exec] 阶段 %s 身份切换 %s -> %s",
                    phase,
                    active_instance.to_log_label(),
                    spec.to_log_label(),
                )
                resolved_device = switch_wechat_instance_and_bootstrap(
                    ui,
                    device=resolved_device,
                    wechat_instance=spec,
                    navigate_to_live_search=True,
                    resume_in_live_room=False,
                    **{
                        k: v
                        for k, v in bootstrap_kwargs.items()
                        if k != "device"
                    },
                )
                ui = apply_instance_to_ui(ui, spec)
                action = "switch"
            else:
                action = "keep"

            assignment_ui = with_live_room_search(ui, search_name)
            enter_live_room_from_search(
                assignment_ui,
                resolved_device,
                search_name,
                send_initial_message=False,
            )
            _maybe_pause_demo(pause, stage=f"阶段 {phase} 已进房，即将发弹幕")

            sent_ok = False
            if message:
                sent_ok = send_live_comment_in_room(
                    assignment_ui,
                    resolved_device,
                    text=message,
                )
            logger.info(
                "[demo][handoff][exec] 阶段 %s 发弹幕 ok=%s text=%r",
                phase,
                sent_ok,
                message,
            )

            exit_result = None
            if exit_between_tasks:
                exit_result = exit_live_room(assignment_ui)
                logger.info(
                    "[demo][handoff][exec] 阶段 %s 任务完成，已退场 ok=%s",
                    phase,
                    (exit_result or {}).get("ok"),
                )

            active_instance = spec
            results.append(
                {
                    "phase": phase,
                    "task_id": task.get("task_id"),
                    "account_id": account_id,
                    "wechat_role": task.get("wechat_role"),
                    "action": action,
                    "message": message,
                    "message_sent": sent_ok,
                    "task_completed": True,
                    "exit_live_room": exit_result,
                    "wechat_instance": spec.to_log_label(),
                }
            )
            _maybe_pause_demo(pause, stage=f"阶段 {phase} 已完成，等待下一阶段")
    finally:
        shutdown_appium_session()

    return {
        "device_id": device.device_id,
        "phases": results,
        "identity_switch_count": sum(1 for x in results if x["action"] == "switch"),
    }


def demo_schedule_handoff(
    *,
    config_path: str = "",
    device_id: str = DEFAULT_DEVICE,
    main_account_id: str = DEFAULT_MAIN_ACCOUNT,
    clone_account_id: str = DEFAULT_CLONE_ACCOUNT,
    room_name: str = "",
    live_id: str = "",
    message_main: str = "",
    message_clone: str = "",
    message_main_again: str = "",
    execute_handoff: bool = False,
    pause: bool = False,
    artifact_dir: str = "",
) -> dict:
    """
    交替任务调度演示：

    1. 主微信发完消息，任务完成
    2. 新任务分配给微信分身，切换身份后处理
    3. 分身完成后，新任务再分配给主微信
    """
    from wechat_channel_live.scheduling_config import find_device, load_scheduling_config

    cfg = load_scheduling_config(config_path or None)
    filtered, main_acc, clone_acc, resolved_device_id = _demo_cfg_for_identity_switch_test(
        cfg,
        device_id=device_id,
        main_account_id=main_account_id,
        clone_account_id=clone_account_id,
    )
    device = find_device(filtered, resolved_device_id)
    if device is None:
        raise RuntimeError(f"未找到设备 {resolved_device_id}")

    room = _resolve_demo_room_target(
        filtered,
        device,
        main_account_id,
        live_id=live_id,
        room_name=room_name or "handoff_test_room",
    )
    tasks = _build_handoff_task_sequence(
        main_account_id=main_account_id,
        clone_account_id=clone_account_id,
        main_nickname=main_acc.display_nickname or main_account_id,
        clone_nickname=clone_acc.display_nickname or clone_account_id,
        room_id=room.room_id,
        room_name=room.search_name,
        message_main=message_main or f"[{main_acc.display_nickname or main_account_id}] 主微信任务1完成",
        message_clone=message_clone or f"[{clone_acc.display_nickname or clone_account_id}] 分身任务2完成",
        message_main_again=message_main_again or f"[{main_acc.display_nickname or main_account_id}] 主微信任务3完成",
    )

    out = (
        Path(artifact_dir).expanduser()
        if artifact_dir
        else _DEMO_ARTIFACT_ROOT / "handoff_schedule"
    )
    out.mkdir(parents=True, exist_ok=True)

    plan = _enrich_handoff_plan(filtered, device, tasks)
    plan["main_account_id"] = main_account_id
    plan["clone_account_id"] = clone_account_id
    plan["mode"] = "execute_handoff" if execute_handoff else "plan_only"
    _log_handoff_timeline(plan)

    plan_path = out / "handoff_plan.json"
    plan_path.write_text(json.dumps(plan, ensure_ascii=False, indent=2), encoding="utf-8")
    logger.info("[demo][handoff] 计划已写入 %s", plan_path)

    if execute_handoff:
        exec_report = execute_handoff_tasks(filtered, device, tasks, pause=pause)
        exec_path = out / "handoff_exec.json"
        exec_path.write_text(json.dumps(exec_report, ensure_ascii=False, indent=2), encoding="utf-8")
        plan["execution"] = exec_report
        logger.info(
            "[demo][handoff] 三阶段交替任务执行完成 phases=%d switches=%d 报告=%s",
            len(exec_report.get("phases") or []),
            exec_report.get("identity_switch_count"),
            exec_path,
        )

    return plan


def demo_list_wechat_packages(*, device_index: int = 0) -> None:
    from wechat_channel_live.scheduling_config import load_scheduling_config, require_devices

    cfg = load_scheduling_config()
    devices = require_devices(cfg)
    if device_index < 0 or device_index >= len(devices):
        raise IndexError(f"device-index={device_index} 超出 devices 范围 (0..{len(devices) - 1})")
    device = devices[device_index]
    packages = adb_list_wechat_packages(device.device_id)
    users = adb_list_android_users(device.device_id)
    guessed_clone_user = adb_guess_clone_android_user(device.device_id)

    print(f"device_id={device.device_id}")
    print("wechat_related_packages:")
    for pkg in packages:
        print(f"  - {pkg}")
    print("android_users:")
    for line in users:
        print(f"  {line}")
    if guessed_clone_user is not None:
        print(f"guessed_clone_android_user={guessed_clone_user}")
        print(
            "suggested_clone_cmd="
            f"python -m wechat_channel_live.test --instance clone --android-user {guessed_clone_user} --hold-sec 30"
        )
    if not packages:
        print("  (未找到 com.tencent.mm 相关包，请确认 adb 已连接且微信已安装)")


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        description="wechat_channel_live 本地 demo（微信分身跑通项目）",
    )
    parser.add_argument(
        "--schedule-handoff-test",
        action="store_true",
        help="交替任务：主微信发完→分身接任务→主微信再接任务（默认仅计划）",
    )
    parser.add_argument(
        "--execute-handoff",
        action="store_true",
        help="与 --schedule-handoff-test 联用：真机三阶段进房发弹幕并切换身份",
    )
    parser.add_argument(
        "--message-main",
        default="",
        help="主微信任务弹幕（T1/T3，可分别用 --message-main-again 覆盖 T3）",
    )
    parser.add_argument(
        "--message-clone",
        default="",
        help="微信分身任务弹幕（T2）",
    )
    parser.add_argument(
        "--message-main-again",
        default="",
        help="主微信第二次任务弹幕（T3）",
    )
    parser.add_argument(
        "--schedule-switch-test",
        action="store_true",
        help="单设备主微信↔分身调度切换测试（默认仅输出计划）",
    )
    parser.add_argument(
        "--execute-switch",
        action="store_true",
        help="与 --schedule-switch-test 联用：真机按分配顺序 bootstrap/切换身份",
    )
    parser.add_argument(
        "--order",
        choices=("main-first", "clone-first", "round-trip"),
        default="main-first",
        help="切换测试的账号顺序（默认 main-first）",
    )
    parser.add_argument(
        "--main-account",
        default=DEFAULT_MAIN_ACCOUNT,
        help=f"主微信账号 ID（默认 {DEFAULT_MAIN_ACCOUNT}）",
    )
    parser.add_argument(
        "--clone-account",
        default=DEFAULT_CLONE_ACCOUNT,
        help=f"微信分身账号 ID（默认 {DEFAULT_CLONE_ACCOUNT}）",
    )
    parser.add_argument(
        "--device",
        default=DEFAULT_DEVICE,
        help=f"测试设备 ID（默认 {DEFAULT_DEVICE}）",
    )
    parser.add_argument(
        "--switch-hold-sec",
        type=float,
        default=2.0,
        help="--execute-switch 每步停留秒数（默认 2）",
    )
    parser.add_argument(
        "--run-project",
        action="store_true",
        help="分身账号跑完整项目：Redis 监测 → 调度 → RPA（默认 wx_003）",
    )
    parser.add_argument(
        "--full-demo",
        action="store_true",
        help="分身完整进房 demo：adb 拉起 → 搜索进房 → 发弹幕 → 退场",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="与 --run-project 联用：仅调度与行为计划，不启动 Appium",
    )
    parser.add_argument(
        "--execute-plan",
        action="store_true",
        help="与 --run-project 联用：真机执行行为 A/B/C",
    )
    parser.add_argument(
        "--account-id",
        default=DEFAULT_CLONE_ACCOUNT,
        help=f"分身 demo 使用的账号 ID（默认 {DEFAULT_CLONE_ACCOUNT}）",
    )
    parser.add_argument(
        "--config",
        default="",
        help="scheduling_config.json 路径",
    )
    parser.add_argument(
        "--artifact-dir",
        default="",
        help="--run-project 报告输出目录",
    )
    parser.add_argument("--live-id", default="", help="--full-demo 指定 Redis live_id")
    parser.add_argument("--room-name", default="", help="--full-demo 进房搜索词")
    parser.add_argument("--message", default="", help="--full-demo 手动弹幕文案")
    parser.add_argument(
        "--no-send",
        action="store_true",
        help="--full-demo 只进房不发弹幕",
    )
    parser.add_argument("--pause", action="store_true", help="--full-demo 各步骤等待 Enter")
    parser.add_argument(
        "--launch-wechat",
        action="store_true",
        help="仅启动微信（主微信或分身，见 --instance）",
    )
    parser.add_argument(
        "--register",
        action="store_true",
        help="执行一键注册 HTTP 请求",
    )
    parser.add_argument("--username", default="影子2号", help="--register 时的用户名")
    parser.add_argument(
        "--device-index",
        type=int,
        default=0,
        help="devices[] 中的设备下标（默认 0）",
    )
    parser.add_argument(
        "--instance",
        choices=("main", "clone"),
        default="main",
        help="启动主微信(main) 或微信分身(clone)，默认 main",
    )
    parser.add_argument(
        "--wechat-package",
        default="",
        help="覆盖微信包名（分身常用，如 com.tencent.mm.clone）",
    )
    parser.add_argument(
        "--wechat-activity",
        default="",
        help="覆盖启动 Activity，默认 com.tencent.mm.ui.LauncherUI",
    )
    parser.add_argument(
        "--android-user",
        type=int,
        default=None,
        help="系统应用双开 user id（与 --instance clone 联用，如 999）",
    )
    parser.add_argument(
        "--no-adb-first",
        action="store_true",
        help="分身模式下不先用 adb 拉起，仅走 Appium start_app",
    )
    parser.add_argument(
        "--list-wechat-packages",
        action="store_true",
        help="列出当前设备上与微信相关的包名及 Android 用户",
    )
    parser.add_argument(
        "--navigate-live",
        action="store_true",
        help="启动后继续点击：发现 → 直播 → 搜索（完整进房前置导航）",
    )
    parser.add_argument(
        "--hold-sec",
        type=int,
        default=30,
        help="--launch-wechat 启动后保持 Appium 会话秒数（默认 30，0 表示立即关闭）",
    )
    parser.add_argument(
        "--no-artifacts",
        action="store_true",
        help="不保存 dump/snapshot",
    )
    args = parser.parse_args(argv)

    if args.register:
        register_new(args.username)
        return

    if args.list_wechat_packages:
        demo_list_wechat_packages(device_index=args.device_index)
        return

    if args.run_project:
        demo_run_project(
            account_id=args.account_id.strip(),
            config_path=args.config.strip(),
            execute_plan=args.execute_plan,
            dry_run=args.dry_run,
            artifact_dir=args.artifact_dir.strip(),
        )
        return

    if args.full_demo:
        demo_clone_full_flow(
            account_id=args.account_id.strip(),
            config_path=args.config.strip(),
            live_id=args.live_id.strip(),
            room_name=args.room_name.strip(),
            message=args.message.strip(),
            send_message=not args.no_send,
            pause=args.pause,
            android_user=args.android_user,
        )
        return

    if args.schedule_handoff_test:
        demo_schedule_handoff(
            config_path=args.config.strip(),
            device_id=args.device.strip(),
            main_account_id=args.main_account.strip(),
            clone_account_id=args.clone_account.strip(),
            room_name=args.room_name.strip(),
            live_id=args.live_id.strip(),
            message_main=args.message_main.strip(),
            message_clone=args.message_clone.strip(),
            message_main_again=args.message_main_again.strip(),
            execute_handoff=args.execute_handoff,
            pause=args.pause,
            artifact_dir=args.artifact_dir.strip(),
        )
        return

    if args.schedule_switch_test:
        demo_schedule_identity_switch(
            config_path=args.config.strip(),
            device_id=args.device.strip(),
            main_account_id=args.main_account.strip(),
            clone_account_id=args.clone_account.strip(),
            order=args.order,
            room_name=args.room_name.strip(),
            live_id=args.live_id.strip(),
            execute_switch=args.execute_switch,
            execute_plan=args.execute_plan,
            navigate_live=args.navigate_live,
            hold_sec=float(args.switch_hold_sec),
            artifact_dir=args.artifact_dir.strip(),
        )
        return

    if args.launch_wechat or (
        not args.register
        and not args.run_project
        and not args.full_demo
        and not args.schedule_switch_test
        and not args.schedule_handoff_test
    ):
        demo_launch_wechat(
            device_index=args.device_index,
            instance=args.instance,
            wechat_package=args.wechat_package.strip(),
            wechat_activity=args.wechat_activity.strip(),
            android_user=args.android_user,
            navigate_to_live_search=args.navigate_live,
            hold_sec=args.hold_sec,
            save_artifacts=not args.no_artifacts,
            adb_first=not args.no_adb_first,
        )
        return

    parser.print_help()


if __name__ == "__main__":
    from wechat_channel_live.log_setup import setup_logging

    setup_logging()
    try:
        main()
    except Exception as exc:
        logger.exception("test.py failed: %s", exc)
        sys.exit(1)
