#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
单设备 Appium 完整 demo：启动 Appium → 打开微信 → 搜索进直播间 → 发送弹幕。

默认设备：scheduling_config.json 中 device_id 以 A 开头的已启用设备（ADDK6R4B25004242）。
默认直播间：Redis ``auto_live:live_rooms`` 中第一个在线直播间（可用 ``--room-name`` 覆盖）。

用法（在仓库根 EdgeCloudEngine-Lite 下）::

    python wechat_channel_live/test2.py
    python wechat_channel_live/test2.py --pause
    python wechat_channel_live/test2.py --room-name 某主播昵称
    python wechat_channel_live/test2.py --message 手动测试弹幕
    python wechat_channel_live/test2.py --open-only
    python wechat_channel_live/test2.py --print-caps
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional

_REPO_ROOT = Path(__file__).resolve().parents[1]
_SDK_ROOT = _REPO_ROOT / "DesktopClientSdk"
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))
if _SDK_ROOT.is_dir() and str(_SDK_ROOT) not in sys.path:
    sys.path.insert(0, str(_SDK_ROOT))

from wechat_channel_live.log_setup import setup_logging

logger = logging.getLogger(__name__)

DEFAULT_DEVICE = "ADDK6R4B25004242"


@dataclass(frozen=True)
class DemoRoomTarget:
    live_id: str
    room_id: str
    search_name: str
    account_id: str


def _resolve_default_device_id(config_path: str = "") -> str:
    """优先取 scheduling_config 中 enabled 且 device_id 以 A 开头的设备。"""
    from wechat_channel_live.scheduling_config import active_devices, load_scheduling_config

    cfg = load_scheduling_config(config_path or None)
    for dev in active_devices(cfg):
        if dev.device_id.upper().startswith("A"):
            return dev.device_id
    devs = active_devices(cfg)
    if devs:
        return devs[0].device_id
    return DEFAULT_DEVICE


def _load_device_config(device_id: str, config_path: str = ""):
    from wechat_channel_live.scheduling_config import find_device, load_scheduling_config

    cfg = load_scheduling_config(config_path or None)
    device = find_device(cfg, device_id)
    if device is None:
        raise RuntimeError(f"scheduling_config.json 中未找到 device_id={device_id}")
    if not device.enabled:
        logger.warning("[demo] 设备 %s 在配置中 enabled=false，仍将尝试连接", device_id)
    return cfg, device


def _resolve_demo_room(
    cfg,
    device,
    *,
    live_id: str = "",
    room_name: str = "",
) -> DemoRoomTarget:
    """从 Redis 或 CLI 参数解析进房目标。"""
    account_id = (device.account_ids[0] if device.account_ids else "acc_1").strip()

    search_name = (room_name or "").strip()
    if search_name:
        rid = (live_id or search_name).strip()
        return DemoRoomTarget(
            live_id=rid,
            room_id=rid,
            search_name=search_name,
            account_id=account_id,
        )

    from wechat_channel_live.collector_auto_live_redis import (
        fetch_live_rooms_from_redis,
        parse_auto_live_redis_config,
    )

    auto_raw = cfg.auto_live or {}
    auto_cfg = parse_auto_live_redis_config(auto_raw)
    rooms = fetch_live_rooms_from_redis(auto_cfg)
    if not rooms:
        raise RuntimeError(
            "Redis 无在线直播间，且未指定 --room-name。"
            "请配置 auto_live 或执行: python wechat_channel_live/test2.py --room-name 主播昵称"
        )

    room = None
    if live_id:
        room = next((r for r in rooms if r.live_id == live_id), None)
        if room is None:
            raise RuntimeError(f"Redis 中未找到 live_id={live_id}")
    else:
        room = rooms[0]

    name = room.live_room_name.strip()
    if not name:
        raise RuntimeError(f"直播间 live_id={room.live_id} 无可用搜索词（txvideo_nickname 等为空）")

    logger.info(
        "[demo] 目标直播间 live_id=%s room_id=%s 搜索词=%r",
        room.live_id,
        room.room_id,
        name,
    )
    return DemoRoomTarget(
        live_id=room.live_id,
        room_id=room.room_id or room.live_id,
        search_name=name,
        account_id=account_id,
    )


def _resolve_comment_text(
    target: DemoRoomTarget,
    cfg,
    *,
    message: str = "",
) -> str:
    """弹幕文案：CLI 指定 > 水军 API > 本地兜底。"""
    fixed = (message or "").strip()
    if fixed:
        logger.info("[demo] 使用手动弹幕: %r", fixed)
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
        raise RuntimeError(f"未获取到弹幕文案（tag={result.tag}），可用 --message 手动指定")
    logger.info("[demo] 弹幕文案 tag=%s text=%r", result.tag, result.text)
    return result.text.strip()


def _maybe_pause(pause: bool, *, stage: str) -> None:
    if not pause:
        return
    logger.info("[demo] %s — 按 Enter 继续，Ctrl+C 退出", stage)
    try:
        input()
    except KeyboardInterrupt:
        raise SystemExit(130)


def step_open_wechat_only(cfg, device, ui, *, pause: bool) -> str:
    from wechat_channel_live.rpa.appium_bootstrap import bootstrap_appium_to_live_search
    from wechat_channel_live.scheduling_config import resolve_appium_connect_kwargs

    kwargs = resolve_appium_connect_kwargs(device)
    serial = bootstrap_appium_to_live_search(
        ui,
        host=kwargs["host"],
        port=kwargs["port"],
        device=device.device_id,
        system_port=kwargs["system_port"],
        extra_caps=kwargs["extra_caps"],
        auto_start_server=kwargs["auto_start_server"],
        check_plugin=kwargs["check_plugin"],
        navigate_to_live_search=False,
    )
    logger.info("[demo] 微信已启动 device=%s", serial)
    _maybe_pause(pause, stage="微信已打开")
    return serial


def step_enter_room_and_send(
    cfg,
    device,
    ui,
    target: DemoRoomTarget,
    *,
    message: str,
    send_message: bool,
    pause: bool,
) -> str:
    """完整链路：导航到搜索页 → 搜索进房 → 发送弹幕。"""
    from wechat_channel_live.rpa.appium_bootstrap import (
        bootstrap_appium_to_live_search,
        enter_live_room_from_search,
        send_live_comment_in_room,
    )
    from wechat_channel_live.scheduling_config import (
        resolve_appium_connect_kwargs,
        with_live_room_search,
    )

    kwargs = resolve_appium_connect_kwargs(device)
    logger.info(
        "[demo] 启动 Appium 并导航到直播搜索页 device=%s",
        device.device_id,
    )
    serial = bootstrap_appium_to_live_search(
        ui,
        host=kwargs["host"],
        port=kwargs["port"],
        device=device.device_id,
        system_port=kwargs["system_port"],
        extra_caps=kwargs["extra_caps"],
        auto_start_server=kwargs["auto_start_server"],
        check_plugin=kwargs["check_plugin"],
        navigate_to_live_search=True,
    )
    _maybe_pause(pause, stage="已到直播搜索页")

    assignment_ui = with_live_room_search(ui, target.search_name)
    logger.info("[demo] 搜索并进房 search_name=%r", target.search_name)
    enter_live_room_from_search(
        assignment_ui,
        serial,
        target.search_name,
        send_initial_message=False,
    )
    _maybe_pause(pause, stage="已进入直播间")

    if send_message:
        text = _resolve_comment_text(target, cfg, message=message)
        ok = send_live_comment_in_room(assignment_ui, serial, text=text)
        if not ok:
            raise RuntimeError("发弹幕失败，请检查 live_chat_button / live_message_send 坐标配置")
        logger.info("[demo] 弹幕已发送 text=%r", text)
        _maybe_pause(pause, stage="弹幕已发送")
    else:
        logger.info("[demo] --no-send：已进房，跳过发弹幕")

    return serial


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="单设备 Appium demo：搜索进直播间并发送弹幕",
    )
    parser.add_argument(
        "--device",
        default="",
        help=f"ADB 设备序列号（默认：config 中 A 开头设备，当前 {DEFAULT_DEVICE}）",
    )
    parser.add_argument("--live-id", default="", help="指定 Redis 中的 live_id")
    parser.add_argument("--room-name", default="", help="进房搜索词（覆盖 Redis 自动选取）")
    parser.add_argument("--message", default="", help="手动指定弹幕文案（跳过水军 API）")
    parser.add_argument(
        "--no-send",
        action="store_true",
        help="只进房，不发送弹幕",
    )
    parser.add_argument("--pause", action="store_true", help="各关键步骤后等待 Enter")
    parser.add_argument(
        "--open-only",
        action="store_true",
        help="仅打开微信，不进房不发弹幕",
    )
    parser.add_argument("--print-caps", action="store_true", help="打印 desired caps 后退出")
    parser.add_argument("--config", default="", help="scheduling_config.json 路径")
    args = parser.parse_args(argv)

    setup_logging()
    from wechat_channel_live.scheduling_config import (
        build_wechat_live_ui,
        resolve_appium_connect_kwargs,
    )

    device_id = (args.device or "").strip() or _resolve_default_device_id(args.config)
    cfg, device = _load_device_config(device_id, args.config)
    ui = build_wechat_live_ui(cfg, device)

    if args.print_caps:
        from wechat_channel_live.rpa.appium_bootstrap import build_wechat_desired_caps
        from wechat_channel_live.scheduling_config import resolve_device_serial

        serial = resolve_device_serial(device.device_id, cfg)
        kwargs = resolve_appium_connect_kwargs(device)
        caps = build_wechat_desired_caps(
            serial,
            ui,
            system_port=kwargs["system_port"],
            extra_caps=kwargs["extra_caps"],
        )
        print(json.dumps(caps, ensure_ascii=False, indent=2))
        return 0

    logger.info(
        "[demo] device=%s account_ids=%s package=%s",
        device.device_id,
        device.account_ids,
        ui.wechat_package,
    )

    try:
        if args.open_only:
            step_open_wechat_only(cfg, device, ui, pause=args.pause)
        else:
            target = _resolve_demo_room(
                cfg,
                device,
                live_id=args.live_id.strip(),
                room_name=args.room_name.strip(),
            )
            step_enter_room_and_send(
                cfg,
                device,
                ui,
                target,
                message=args.message.strip(),
                send_message=not args.no_send,
                pause=args.pause,
            )
    except KeyboardInterrupt:
        logger.info("[demo] 用户中断")
        return 130
    except Exception as e:
        logger.exception("[demo] 失败: %s", e)
        return 1
    finally:
        try:
            from wechat_channel_live.rpa.appium_bootstrap import (
                exit_live_room,
                shutdown_appium_session,
            )

            if args.open_only:
                shutdown_appium_session()
            else:
                exit_result = exit_live_room(ui)
                logger.info("[demo] 直播间退场 ok=%s clicked=%s", exit_result.get("ok"), exit_result.get("clicked"))
            logger.info("[demo] Appium 会话已关闭")
        except Exception as e:
            logger.warning("[demo] 关闭 Appium 失败: %s", e)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
