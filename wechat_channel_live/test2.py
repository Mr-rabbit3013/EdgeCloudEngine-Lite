#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
单设备 RPA 调试 demo（默认 e4acfeba），流程与 ``rpa/device_runner.py`` 一致。

用法（在仓库根 EdgeCloudEngine-Lite 下）::

    # 仅测 Appium 会话（不导航微信）
    python wechat_channel_live/test2.py --step init

    # 启动 Appium + 打开微信 + 进入直播搜索页（与 RPA bootstrap 相同）
    python wechat_channel_live/test2.py --step bootstrap

    # bootstrap 后搜索并进入直播间（需指定搜索词或从 Redis 取）
    python wechat_channel_live/test2.py --step enter --live-room 棋牌尊者
    python wechat_channel_live/test2.py --step enter --from-redis

    # 完整流程：bootstrap → 进房 → 行为 A 计划（可选 --execute-plan 真发评论）
    python wechat_channel_live/test2.py --step all --from-redis
    python wechat_channel_live/test2.py --step all --live-room 棋牌尊者 --execute-plan

    # 打印将要使用的 desired caps
    python wechat_channel_live/test2.py --print-caps

    # 每步完成后暂停，便于肉眼观察
    python wechat_channel_live/test2.py --step bootstrap --pause
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

_REPO_ROOT = Path(__file__).resolve().parents[1]
_SDK_ROOT = _REPO_ROOT / "DesktopClientSdk"
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))
if _SDK_ROOT.is_dir() and str(_SDK_ROOT) not in sys.path:
    sys.path.insert(0, str(_SDK_ROOT))

from wechat_channel_live.log_setup import setup_logging

logger = logging.getLogger(__name__)

DEFAULT_DEVICE = "e4acfeba"
DEFAULT_ACCOUNT = "acc_2"
DEFAULT_OUT = _REPO_ROOT / "wechat_channel_live" / "debug_out"


def _load_device_config(device_id: str, config_path: str = ""):
    from wechat_channel_live.scheduling_config import load_scheduling_config

    cfg = load_scheduling_config(config_path or None)
    device = next((d for d in cfg.devices if d.device_id == device_id), None)
    if device is None:
        raise RuntimeError(f"scheduling_config.json 中未找到 device_id={device_id}")
    return cfg, device


def _build_ui(cfg, device):
    from wechat_channel_live.scheduler_runner import apply_wechat_ui_overrides
    from wechat_channel_live.rpa.wechat_live_ui_config import WeChatLiveUIConfig

    ui_overrides = {**cfg.wechat_ui, **device.wechat_ui}
    return apply_wechat_ui_overrides(WeChatLiveUIConfig(), ui_overrides)


def _appium_connect_kwargs(device, *, auto_start_server: bool = True) -> Dict[str, Any]:
    host = device.appium_host or os.environ.get("APPIUM_HOST", "127.0.0.1")
    port = device.appium_port if device.appium_port is not None else int(
        os.environ.get("APPIUM_PORT", "4723")
    )
    system_port = device.system_port if device.system_port is not None else 8201
    return {
        "host": host,
        "port": port,
        "device": device.device_id,
        "system_port": system_port,
        "extra_caps": dict(device.appium_caps or {}),
        "auto_start_server": auto_start_server,
        "check_plugin": False,
    }


def _resolve_live_room_name(
    *,
    live_room: str,
    from_redis: bool,
    live_id: str,
    config_path: str,
) -> str:
    if live_room.strip():
        return live_room.strip()

    if not from_redis:
        cfg, _ = _load_device_config(DEFAULT_DEVICE, config_path)
        fallback = str(cfg.wechat_ui.get("live_room") or "").strip()
        if fallback:
            return fallback
        raise RuntimeError("请指定 --live-room 或 --from-redis")

    from wechat_channel_live.collector_auto_live_redis import (
        fetch_live_rooms_from_redis,
        parse_auto_live_redis_config,
    )
    from wechat_channel_live.scheduling_config import load_scheduling_config

    cfg = load_scheduling_config(config_path or None)
    auto_cfg = parse_auto_live_redis_config(cfg.auto_live or None)
    rooms = fetch_live_rooms_from_redis(auto_cfg)
    if not rooms:
        raise RuntimeError("Redis 无在线直播间")

    if live_id.strip():
        room = next((r for r in rooms if r.live_id == live_id.strip()), None)
        if room is None:
            raise RuntimeError(f"未找到 live_id={live_id}")
    else:
        room = rooms[0]

    name = (room.live_description or room.game_name or room.live_id or "").strip()
    logger.info(
        "从 Redis 选取直播间 live_id=%s room_id=%s 搜索词=%s",
        room.live_id,
        room.room_id,
        name,
    )
    return name or room.live_id


def _maybe_pause(pause: bool, label: str) -> None:
    if not pause:
        return
    logger.info("[demo] 步骤完成: %s — 按 Enter 继续，Ctrl+C 退出", label)
    try:
        input()
    except KeyboardInterrupt:
        raise SystemExit(130)


def _capture_artifacts(out_dir: Path, device_id: str, prefix: str) -> Dict[str, str]:
    from wechat_channel_live.rpa.ui_capture import capture_screen_and_hierarchy

    out_dir.mkdir(parents=True, exist_ok=True)
    meta = capture_screen_and_hierarchy(
        out_dir,
        prefix=prefix,
        device_id=device_id,
    )
    logger.info("[demo] 截图/层级已保存: %s", meta)
    return meta


def step_init_only(cfg, device, ui, *, pause: bool) -> str:
    """仅创建 Appium 会话，不打开微信（排查 hidden_api_policy / adb 权限）。"""
    from auto_engine_client.api.appium.automator import get_display_height, get_display_width, init_appium
    from auto_engine_client.cloud_engine_context import logger as engine_logger
    from auto_engine_client.drivers.appium_impl import ensure_appium_environment
    from wechat_channel_live.rpa.appium_bootstrap import build_wechat_desired_caps, load_sdk_env
    from wechat_channel_live.scheduling_config import resolve_device_serial

    load_sdk_env()
    kwargs = _appium_connect_kwargs(device)
    serial = resolve_device_serial(device.device_id, cfg)
    caps = build_wechat_desired_caps(
        serial, ui, system_port=kwargs["system_port"], extra_caps=kwargs["extra_caps"]
    )
    logger.info("[demo][init] desired_caps=%s", json.dumps(caps, ensure_ascii=False))

    ensure_appium_environment(
        host=kwargs["host"],
        port=kwargs["port"],
        base_path="/",
        auto_start_server=kwargs["auto_start_server"],
        check_plugin=False,
        wait_seconds=8,
    )
    init_appium(
        remote_url=f"http://{kwargs['host']}:{kwargs['port']}/wd/hub",
        desired_caps=caps,
    )
    w, h = get_display_width(), get_display_height()
    engine_logger.info("[demo][init] device=%s display=%sx%s", serial, w, h)
    _maybe_pause(pause, "init（Appium 会话已建立）")
    return serial


def step_bootstrap(cfg, device, ui, *, pause: bool) -> str:
    from wechat_channel_live.rpa.appium_bootstrap import bootstrap_appium_to_live_search

    kwargs = _appium_connect_kwargs(device)
    logger.info("[demo][bootstrap] 参数=%s", kwargs)
    serial = bootstrap_appium_to_live_search(ui, **kwargs)
    logger.info("[demo][bootstrap] 已进入直播搜索页 device=%s", serial)
    _maybe_pause(pause, "bootstrap（直播搜索页）")
    return serial


def step_enter(
    cfg,
    device,
    ui,
    *,
    live_room_name: str,
    send_message: bool,
    pause: bool,
    out_dir: Path,
    serial: Optional[str] = None,
) -> str:
    from wechat_channel_live.rpa.appium_bootstrap import enter_live_room_from_search

    if serial is None:
        serial = step_bootstrap(cfg, device, ui, pause=False)
    else:
        logger.info("[demo][enter] 复用已有会话 device=%s", serial)

    logger.info("[demo][enter] 搜索并进入直播间: %s", live_room_name)
    enter_live_room_from_search(
        ui,
        serial,
        live_room_name,
        send_initial_message=send_message,
    )
    _capture_artifacts(out_dir / device.device_id, device.device_id, "after_enter")
    _maybe_pause(pause, f"enter（已进入 {live_room_name}）")
    return serial


def step_behavior(
    cfg,
    device,
    ui,
    *,
    live_room_name: str,
    room_id: str,
    account_id: str,
    execute_plan: bool,
    pause: bool,
    out_dir: Path,
    serial: Optional[str] = None,
) -> None:
    from auto_engine_client.api.appium.automator import engine_appium
    from wechat_channel_live.behavior_a import BehaviorAEngine
    from wechat_channel_live.models import BehaviorAContext, LiveRoomRuntimeSnapshot
    from wechat_channel_live.rpa.appium_behavior_executor import (
        AppiumBehaviorAExecutor,
        execute_behavior_a_plan,
    )
    from wechat_channel_live.rpa.wechat_channels_nav import WeChatChannelsNav
    from wechat_channel_live.scheduler_runner import _load_strategy_config, build_account_pool
    from wechat_channel_live.scheduling_config import build_behavior_a_config

    if serial is None:
        serial = step_enter(
            cfg,
            device,
            ui,
            live_room_name=live_room_name,
            send_message=False,
            pause=False,
            out_dir=out_dir,
        )

    pool = build_account_pool(cfg)
    snap = pool.get_runtime_snapshot(account_id)
    if snap is None:
        raise RuntimeError(f"账号 {account_id} 不在 scheduling_config accounts 中")

    strategy_cfg = _load_strategy_config(cfg)
    behavior_cfg = build_behavior_a_config(cfg)
    engine = BehaviorAEngine(
        behavior_cfg,
        participation_cfg=strategy_cfg,
        max_accounts_per_room=cfg.max_accounts_per_room,
    )
    ctx = BehaviorAContext(
        room=LiveRoomRuntimeSnapshot(
            room_id=room_id,
            demand_score=100.0,
            danmu_density_metric=0.0,
            like_rate_5m=0.0,
        ),
        account=snap,
    )
    plan = engine.maybe_plan(ctx, higher_priority_pending=False, skip_participation_roll=True)
    logger.info(
        "[demo][behavior] 账号=%s room=%s action=%s reason=%s text=%r",
        account_id,
        room_id,
        plan.action.value,
        plan.reason_trace,
        plan.text,
    )

    if not execute_plan:
        logger.info("[demo][behavior] 未加 --execute-plan，仅打印计划，不执行点击/发评")
        _maybe_pause(pause, "behavior（计划已生成，未执行）")
        return

    nav = WeChatChannelsNav(ui, engine_appium.driver)
    executor = AppiumBehaviorAExecutor(ui=ui, nav=nav)
    ok = execute_behavior_a_plan(
        executor,
        plan,
        room_id=room_id,
        account_id=account_id,
        delay=True,
    )
    logger.info("[demo][behavior] 执行结果 ok=%s action=%s", ok, plan.action.value)
    _capture_artifacts(out_dir / device.device_id, device.device_id, "after_behavior")
    _maybe_pause(pause, "behavior（已执行）")


def run_via_device_runner(
    cfg,
    device,
    *,
    live_room_name: str,
    room_id: str,
    account_id: str,
    execute_plan: bool,
    out_dir: Path,
) -> dict:
    """直接走 device_runner 单设备路径，与调度 RPA 完全一致。"""
    from wechat_channel_live.rpa.device_runner import _run_rpa_on_device_impl
    from wechat_channel_live.scheduling_config import build_rpa_concurrency_config

    assignment = {
        "account_id": account_id,
        "room_id": room_id,
        "room_name": live_room_name,
        "room_demand_score": 100.0,
        "participation_prob": 1.0,
    }
    rpa_cfg = build_rpa_concurrency_config(cfg)
    logger.info(
        "[demo][runner] 调用 _run_rpa_on_device_impl device=%s assignment=%s",
        device.device_id,
        assignment,
    )
    return _run_rpa_on_device_impl(
        device,
        cfg,
        [assignment],
        {room_id: 100.0},
        out_dir,
        execute_plan=execute_plan,
        rpa_cfg=rpa_cfg,
        pool=None,
        engine=None,
        appium_host=device.appium_host,
        appium_port=device.appium_port,
        system_port=device.system_port,
        appium_auto_start_server=True,
    )


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=f"单设备 RPA 调试 demo（默认 {DEFAULT_DEVICE}）")
    parser.add_argument("--device", default=DEFAULT_DEVICE, help="ADB 设备序列号")
    parser.add_argument("--account", default=DEFAULT_ACCOUNT, help="绑定的账号 id")
    parser.add_argument(
        "--step",
        choices=("init", "bootstrap", "enter", "behavior", "all", "runner"),
        default="bootstrap",
        help="init=仅会话; bootstrap=到搜索页; enter=进房; behavior=行为A; all=enter+behavior; runner=走 device_runner",
    )
    parser.add_argument("--live-room", default="", help="直播间搜索词（房间名）")
    parser.add_argument("--room-id", default="", help="直播间 id（behavior/runner 用，默认与 live-room 相同）")
    parser.add_argument("--from-redis", action="store_true", help="从 Redis 在线直播间取搜索词")
    parser.add_argument("--live-id", default="", help="配合 --from-redis 指定 live_id")
    parser.add_argument("--execute-plan", action="store_true", help="behavior/all/runner 时真机执行行为")
    parser.add_argument("--send-message", action="store_true", help="enter 时发送 wechat_ui.live_message")
    parser.add_argument("--pause", action="store_true", help="每步完成后等待 Enter")
    parser.add_argument("--print-caps", action="store_true", help="打印 desired caps 后退出")
    parser.add_argument("--config", default="", help="scheduling_config.json 路径")
    parser.add_argument(
        "--out-dir",
        default=str(DEFAULT_OUT),
        help="截图/dump 输出目录",
    )
    args = parser.parse_args(argv)

    setup_logging()
    cfg, device = _load_device_config(args.device, args.config)
    ui = _build_ui(cfg, device)
    out_dir = Path(args.out_dir)

    if args.print_caps:
        from wechat_channel_live.rpa.appium_bootstrap import build_wechat_desired_caps
        from wechat_channel_live.scheduling_config import resolve_device_serial

        serial = resolve_device_serial(device.device_id, cfg)
        kwargs = _appium_connect_kwargs(device)
        caps = build_wechat_desired_caps(
            serial,
            ui,
            system_port=kwargs["system_port"],
            extra_caps=kwargs["extra_caps"],
        )
        print(json.dumps(caps, ensure_ascii=False, indent=2))
        return 0

    live_room_name = _resolve_live_room_name(
        live_room=args.live_room,
        from_redis=args.from_redis,
        live_id=args.live_id,
        config_path=args.config,
    )
    room_id = args.room_id.strip() or live_room_name

    logger.info(
        "[demo] device=%s account=%s step=%s live_room=%r room_id=%s out=%s",
        device.device_id,
        args.account,
        args.step,
        live_room_name,
        room_id,
        out_dir,
    )

    serial: Optional[str] = None
    try:
        if args.step == "init":
            step_init_only(cfg, device, ui, pause=args.pause)
        elif args.step == "bootstrap":
            serial = step_bootstrap(cfg, device, ui, pause=args.pause)
        elif args.step == "enter":
            serial = step_enter(
                cfg,
                device,
                ui,
                live_room_name=live_room_name,
                send_message=args.send_message,
                pause=args.pause,
                out_dir=out_dir,
            )
        elif args.step == "behavior":
            step_behavior(
                cfg,
                device,
                ui,
                live_room_name=live_room_name,
                room_id=room_id,
                account_id=args.account,
                execute_plan=args.execute_plan,
                pause=args.pause,
                out_dir=out_dir,
            )
        elif args.step == "all":
            serial = step_enter(
                cfg,
                device,
                ui,
                live_room_name=live_room_name,
                send_message=args.send_message,
                pause=False,
                out_dir=out_dir,
            )
            step_behavior(
                cfg,
                device,
                ui,
                live_room_name=live_room_name,
                room_id=room_id,
                account_id=args.account,
                execute_plan=args.execute_plan,
                pause=args.pause,
                out_dir=out_dir,
                serial=serial,
            )
        elif args.step == "runner":
            report = run_via_device_runner(
                cfg,
                device,
                live_room_name=live_room_name,
                room_id=room_id,
                account_id=args.account,
                execute_plan=args.execute_plan,
                out_dir=out_dir,
            )
            print(json.dumps(report, ensure_ascii=False, indent=2, default=str))
    except KeyboardInterrupt:
        logger.info("[demo] 用户中断")
        return 130
    except Exception as e:
        logger.exception("[demo] 失败: %s", e)
        return 1
    finally:
        if args.step != "runner":
            try:
                from wechat_channel_live.rpa.appium_bootstrap import shutdown_appium_session

                shutdown_appium_session()
                logger.info("[demo] Appium 会话已关闭")
            except Exception as e:
                logger.warning("[demo] 关闭 Appium 失败: %s", e)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
