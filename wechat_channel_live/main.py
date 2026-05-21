# -*- coding: utf-8 -*-
"""
微信视频号水军助手 — 服务入口：Redis 直播间监测 + 调度 + 可选真机 RPA。

每 5 分钟从 Redis ``auto_live:live_rooms`` 拉取在线直播间，结合 ``auto_live:live_metrics``
指标打分，再调用调度引擎分配账号任务。Android 设备在配置文件中批量声明，无需命令行传参。

用法（在仓库根 ``EdgeCloudEngine-Lite`` 下）::

  # 单次：从 Redis 发现直播间 → 打分 → 调度（不启动 Appium）
  python -m wechat_channel_live.main --dry-run

  # 持续每 5 分钟监测 Redis 并调度
  python -m wechat_channel_live.main --scheduler-loop --dry-run

  # 真机：按 scheduling_config.json 中 devices[] 逐台执行
  python -m wechat_channel_live.main --scheduler-loop --execute-plan

  # 打印唯一配置文件路径
  python -m wechat_channel_live.main --print-config-path

所有设备、账号、Redis 连接均配置在 ``wechat_channel_live/scheduling_config.json``。
可选环境变量 ``WECHAT_SCHEDULING_CONFIG`` 指向其他路径。
"""
from __future__ import annotations

import argparse
import json
import logging
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)

_THIS = Path(__file__).resolve()
_REPO_ROOT = _THIS.parent.parent
_SDK_ROOT = _REPO_ROOT / "DesktopClientSdk"
if _SDK_ROOT.is_dir() and str(_SDK_ROOT) not in sys.path:
    sys.path.insert(0, str(_SDK_ROOT))
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

_ARTIFACT_SUBDIR = "wechat_channel_live_artifacts"

from wechat_channel_live.log_setup import setup_logging
from wechat_channel_live.scheduling_config import (  # noqa: E402
    CONFIG_FILE_PATH,
    DeviceConfig,
    SchedulingConfig,
    build_scheduler_loop_config,
    load_scheduling_config,
    require_devices,
)
from dataclasses import replace

from wechat_channel_live.scheduler_runner import (  # noqa: E402
    apply_wechat_ui_overrides,
    run_logic_only,
    run_scheduler_loop,
    run_scheduling_core,
)


def _assignments_for_device(
    assignments: List[Any],
    device: DeviceConfig,
) -> List[Any]:
    allowed = set(device.account_ids)
    return [a for a in assignments if a.account.id in allowed]


def _resolve_live_room_search_name(
    assignments: List[Any],
    cfg: SchedulingConfig,
) -> str:
    """RPA 搜索进房关键词：优先 Redis 分配房间的 txvideo_nickname（存于 assignment.room.name）。"""
    if assignments:
        best = max(assignments, key=lambda a: float(getattr(a, "room_demand_score", 0.0)))
        name = (best.room.name or "").strip()
        if name:
            return name
    return str(cfg.wechat_ui.get("live_room") or "").strip()


def _apply_live_room_search_to_ui(ui: Any, live_room_name: str) -> Any:
    if live_room_name:
        return replace(ui, live_room=live_room_name)
    return ui


def _gate_assignments_by_participation_prob(
    assignments: List[Any],
) -> tuple[List[Any], List[dict]]:
    """对每条调度分配按 Step3 的 P 掷骰，决定是否执行 RPA。"""
    from wechat_channel_live.triggers import roll_rpa_execution

    passed: List[Any] = []
    gates: List[dict] = []
    for assignment in assignments:
        gate_result = roll_rpa_execution(
            account_id=assignment.account.id,
            room_id=assignment.room.id,
            participation_prob=float(assignment.participation_prob),
            nickname=getattr(assignment.account, "nickname", "") or assignment.account.id,
            room_name=getattr(assignment.room, "name", "") or assignment.room.id,
        )
        gates.append(gate_result.to_dict())
        if gate_result.execute_rpa:
            passed.append(assignment)

    return passed, gates


def _run_rpa_on_device(
    device: DeviceConfig,
    cfg: SchedulingConfig,
    core: Dict[str, Any],
    out_dir: Path,
    *,
    execute_plan: bool,
) -> dict:
    from auto_engine_client.api.appium.automator import (
        engine_appium,
        get_display_height,
        get_display_width,
    )
    from auto_engine_client.cloud_engine_context import logger as engine_logger

    from wechat_channel_live.behavior_a import BehaviorAActionKind
    from wechat_channel_live.models import BehaviorAContext, LiveRoomRuntimeSnapshot
    from wechat_channel_live.rpa.appium_behavior_executor import (
        AppiumBehaviorAExecutor,
        execute_behavior_a_plan,
    )
    from wechat_channel_live.rpa.appium_bootstrap import (
        bootstrap_appium_for_wechat,
        shutdown_appium_session,
    )
    from wechat_channel_live.rpa.ui_capture import capture_screen_and_hierarchy
    from wechat_channel_live.rpa.wechat_channels_nav import WeChatChannelsNav
    from wechat_channel_live.rpa.wechat_live_ui_config import WeChatLiveUIConfig

    ui_overrides = {**cfg.wechat_ui, **device.wechat_ui}
    ui = apply_wechat_ui_overrides(WeChatLiveUIConfig(), ui_overrides)

    device_report: dict = {
        "device_id": device.device_id,
        "account_ids": device.account_ids,
        "artifacts": None,
        "navigation_ok": None,
        "participation_gates": [],
        "behavior_a": [],
        "behavior_a_exec": [],
    }

    cycle = core["cycle"]
    engine = core["engine"]
    pool = core["pool"]
    device_assignments = _assignments_for_device(cycle.assignments, device)

    if not device_assignments:
        device_report["behavior_a"] = [{"note": "本设备无分配任务"}]
        return device_report

    rpa_assignments, participation_gates = _gate_assignments_by_participation_prob(device_assignments)
    device_report["participation_gates"] = participation_gates

    if not rpa_assignments:
        logger.info(
            "[调度决策][RPA][参与概率P] device=%s 本轮全部未命中，跳过 RPA（不启动 Appium）",
            device.device_id,
        )
        device_report["rpa_skipped"] = "participation_prob_gate_all_miss"
        return device_report

    logger.info(
        "[调度决策][RPA][参与概率P] device=%s 命中 %d/%d 条，启动 Appium 并进入直播间",
        device.device_id,
        len(rpa_assignments),
        len(device_assignments),
    )

    live_room_search = _resolve_live_room_search_name(rpa_assignments, cfg)
    ui = _apply_live_room_search_to_ui(ui, live_room_search)
    if live_room_search:
        logger.info(
            "[调度决策][RPA] device=%s 进房搜索词(Redis txvideo_nickname): %s",
            device.device_id,
            live_room_search,
        )

    bootstrap_appium_for_wechat(ui, device=device.device_id)
    try:
        try:
            w, h = get_display_width(), get_display_height()
            engine_logger.info("device=%s display=%sx%s", device.device_id, w, h)
        except Exception as e:
            engine_logger.warning("get_display_* failed device=%s: %s", device.device_id, e)

        nav = WeChatChannelsNav(ui, engine_appium.driver)
        # bootstrap_appium_for_wechat 已完成发现页→直播→进房，无需重复导航
        device_report["navigation_ok"] = True

        device_out = out_dir / device.device_id
        device_out.mkdir(parents=True, exist_ok=True)
        meta = capture_screen_and_hierarchy(
            device_out,
            prefix=f"wechat_live_{device.device_id}",
            device_id=device.device_id,
        )
        device_report["artifacts"] = meta

        for assignment in rpa_assignments:
            score = float(core["room_scores"].get(assignment.room.id, assignment.room_demand_score))
            snap = pool.get_runtime_snapshot(assignment.account.id)
            if snap is None:
                continue
            ctx = BehaviorAContext(
                room=LiveRoomRuntimeSnapshot(
                    room_id=assignment.room.id,
                    demand_score=score,
                    danmu_density_metric=0.0,
                    like_rate_5m=0.0,
                ),
                account=snap,
            )
            plan = engine.maybe_plan(
                ctx,
                higher_priority_pending=False,
                skip_participation_roll=True,
            )
            logger.info(
                "[调度决策][RPA][行为计划] 账号=%s 直播间=%s action=%s reason=%s",
                assignment.account.id,
                assignment.room.id,
                plan.action.value,
                plan.reason_trace,
            )
            entry = {
                "assignment": {
                    "account_id": assignment.account.id,
                    "room_id": assignment.room.id,
                    "participation_prob": assignment.participation_prob,
                },
                "action": plan.action.value,
                "text": plan.text,
                "reason": plan.reason_trace,
                "delay": plan.delay_before_execute_sec,
            }
            device_report["behavior_a"].append(entry)

            if execute_plan:
                has_ui = bool(ui.live_comment_edit_hint or ui.live_like_text_or_desc)
                if not has_ui:
                    device_report["behavior_a_exec"].append(
                        {
                            "account_id": assignment.account.id,
                            "skipped": "未配置 live_comment_edit_hint / live_like_text_or_desc",
                        }
                    )
                else:
                    executor = AppiumBehaviorAExecutor(ui=ui, nav=nav)
                    ok = execute_behavior_a_plan(
                        executor,
                        plan,
                        room_id=assignment.room.id,
                        account_id=assignment.account.id,
                        delay=True,
                    )
                    logger.info(
                        "[调度决策][RPA][行为执行] 账号=%s 直播间=%s action=%s ok=%s",
                        assignment.account.id,
                        assignment.room.id,
                        plan.action.value,
                        ok,
                    )
                    device_report["behavior_a_exec"].append(
                        {"account_id": assignment.account.id, "ok": ok, "plan_action": plan.action.value}
                    )
                    if plan.action == BehaviorAActionKind.TEXT_COMMENT and plan.text:
                        engine.confirm_text_used(ctx.room.room_id, plan.text)
            else:
                device_report["behavior_a_exec"].append(
                    {"account_id": assignment.account.id, "skipped": "未加 --execute-plan"}
                )
    finally:
        shutdown_appium_session()

    return device_report


def run_rpa_for_cycle(
    cfg: SchedulingConfig,
    core: Dict[str, Any],
    out_dir: Path,
    *,
    execute_plan: bool,
    cycle_index: int = 0,
) -> dict:
    """对单轮调度结果在各设备上执行真机 RPA。"""
    from wechat_channel_live.triggers import log_rpa_participation_gate_summary

    require_devices(cfg)

    cycle_out = out_dir / f"cycle_{cycle_index:04d}"
    cycle_out.mkdir(parents=True, exist_ok=True)
    report: dict = {"cycle_index": cycle_index, "devices": [], "participation_gates": []}
    all_gates: List[dict] = []
    logger.info("[调度决策][RPA] 周期 #%d 开始 P 掷骰并执行 RPA", cycle_index)
    for device in cfg.devices:
        logger.info("[调度决策][RPA] 设备 %s，绑定账号 %s", device.device_id, device.account_ids)
        device_report = _run_rpa_on_device(
            device, cfg, core, cycle_out, execute_plan=execute_plan
        )
        report["devices"].append(device_report)
        all_gates.extend(device_report.get("participation_gates") or [])

    report["participation_gates"] = all_gates
    log_rpa_participation_gate_summary(all_gates, cycle_index=cycle_index)

    report_path = cycle_out / "rpa_report.json"
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return report


def run_rpa_and_scheduling(
    cfg: SchedulingConfig,
    out_dir: Path,
    *,
    execute_plan: bool,
) -> dict:
    require_devices(cfg)

    core = run_scheduling_core(cfg)
    report: dict = {
        "rpa": True,
        "execute_plan": execute_plan,
        "scheduling": core["scheduling"],
        "room_demand_scores": core["room_demand_scores"],
        "devices": [],
    }

    out_dir.mkdir(parents=True, exist_ok=True)
    all_gates: List[dict] = []
    for device in cfg.devices:
        logger.info("[调度决策][RPA] 设备 %s，绑定账号 %s", device.device_id, device.account_ids)
        device_report = _run_rpa_on_device(device, cfg, core, out_dir, execute_plan=execute_plan)
        report["devices"].append(device_report)
        all_gates.extend(device_report.get("participation_gates") or [])

    from wechat_channel_live.triggers import log_rpa_participation_gate_summary

    log_rpa_participation_gate_summary(all_gates)

    report_path = out_dir / "scheduling_report.json"
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    logger.info("报告已写入: %s", report_path)
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description="微信视频号水军助手：Redis 监测 + 调度 + RPA")
    parser.add_argument("--dry-run", action="store_true", help="仅调度与行为计划，不启动 Appium")
    parser.add_argument(
        "--execute-plan",
        action="store_true",
        help="真机流程后对各设备上的调度分配执行行为 A（需配置控件 hint）",
    )
    parser.add_argument(
        "--config",
        type=str,
        default="",
        help=f"覆盖默认配置文件路径（默认 {CONFIG_FILE_PATH}）",
    )
    parser.add_argument(
        "--artifact-dir",
        type=str,
        default="",
        help=f"UI 输出目录，默认 <repo>/tests/{_ARTIFACT_SUBDIR}/",
    )
    parser.add_argument(
        "--scheduler-loop",
        action="store_true",
        help="持续每 5 分钟从 Redis 监测直播间、打分并调度（Ctrl+C 退出）",
    )
    parser.add_argument(
        "--interval-sec",
        type=float,
        default=0.0,
        help="调度循环间隔秒数，默认 300（5 分钟）",
    )
    parser.add_argument(
        "--max-cycles",
        type=int,
        default=0,
        help="调度循环最多执行轮数，0 表示无限",
    )
    parser.add_argument(
        "--report-dir",
        type=str,
        default="",
        help="调度循环每轮 JSON 报告输出目录",
    )
    parser.add_argument(
        "--print-config-path",
        action="store_true",
        help="打印唯一配置文件路径后退出",
    )
    args = parser.parse_args()

    setup_logging()

    if args.print_config_path:
        logger.info("配置文件路径: %s", CONFIG_FILE_PATH.resolve())
        return

    cfg = load_scheduling_config(args.config or None)

    loop_cfg = build_scheduler_loop_config(cfg)
    interval_sec = args.interval_sec if args.interval_sec > 0 else loop_cfg.interval_sec
    max_cycles = args.max_cycles if args.max_cycles > 0 else None
    report_dir = Path(args.report_dir).expanduser() if args.report_dir else None

    if args.scheduler_loop:
        artifact_base = (
            Path(args.artifact_dir).expanduser()
            if args.artifact_dir
            else _REPO_ROOT / "tests" / _ARTIFACT_SUBDIR
        )

        def _after_cycle(
            loop_cfg: SchedulingConfig,
            _report: dict,
            core: dict,
            cycle_index: int,
        ) -> None:
            if args.dry_run:
                return
            run_rpa_for_cycle(
                loop_cfg,
                core,
                artifact_base,
                execute_plan=args.execute_plan,
                cycle_index=cycle_index,
            )

        run_scheduler_loop(
            cfg,
            interval_sec=interval_sec,
            max_cycles=max_cycles,
            report_dir=report_dir,
            on_cycle_complete=_after_cycle if not args.dry_run else None,
        )
        return

    if args.dry_run:
        run_logic_only(cfg)
        return

    out = Path(args.artifact_dir) if args.artifact_dir else _REPO_ROOT / "tests" / _ARTIFACT_SUBDIR
    run_rpa_and_scheduling(cfg, out, execute_plan=args.execute_plan)


if __name__ == "__main__":
    try:
        main()
    except Exception:
        try:
            from auto_engine_client.cloud_engine_context import logger as engine_logger

            engine_logger.exception("wechat_channel_live.main failed")
        except Exception:
            import traceback

            traceback.print_exc()
        raise
