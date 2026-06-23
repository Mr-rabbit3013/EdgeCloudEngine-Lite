# -*- coding: utf-8 -*-
"""单设备 RPA 执行：P 门控、多直播间进房、行为 A/B。"""

from __future__ import annotations

import logging
import time
from dataclasses import asdict, dataclass, replace
from pathlib import Path
from typing import Any, Dict, List, Optional

from wechat_channel_live.scheduling_config import (
    DeviceConfig,
    RpaConcurrencyConfig,
    SchedulingConfig,
    active_devices,
    build_account_policy_config,
    build_behavior_a_config,
    build_rpa_concurrency_config,
    build_wechat_live_ui,
    load_scheduling_config,
    resolve_appium_connect_kwargs,
    resolve_device_appium_port,
    resolve_live_room_search_name,
    resolve_send_initial_message,
    with_live_room_search,
)

logger = logging.getLogger(__name__)


@dataclass
class DeviceRpaJob:
    """跨进程/线程传递的设备 RPA 任务（可 pickle）。"""

    device_id: str
    account_ids: List[str]
    assignments: List[Dict[str, Any]]
    room_scores: Dict[str, float]
    out_dir: str
    execute_plan: bool
    config_path: str = ""
    startup_delay_sec: float = 0.0
    appium_host: str = ""
    appium_port: Optional[int] = None
    system_port: Optional[int] = None
    device_index: int = 0
    appium_auto_start_server: bool = True
    multi_room_per_device: bool = True
    max_rooms_per_device_per_cycle: int = 0
    participation_gates: Optional[List[Dict[str, Any]]] = None
    pool_snapshots: Optional[List[Dict[str, Any]]] = None


def serialize_account_pool_snapshots(pool: Any) -> List[Dict[str, Any]]:
    """主进程账号池快照，供并发子进程还原在场/计划退场状态。"""
    snapshots: List[Dict[str, Any]] = []
    for entry in getattr(pool, "entries", []) or []:
        snap = entry.snapshot
        data = asdict(snap)
        data["health"] = snap.health.value
        snapshots.append(data)
    return snapshots


def deserialize_account_pool(snapshots: Optional[List[Dict[str, Any]]]) -> Any:
    from wechat_channel_live.account_pool import AccountPool
    from wechat_channel_live.models import AccountHealth, AccountRuntimeSnapshot

    pool = AccountPool()
    if not snapshots:
        return pool
    for raw in snapshots:
        data = dict(raw)
        health = data.get("health", AccountHealth.NORMAL.value)
        if isinstance(health, str):
            data["health"] = AccountHealth(health)
        pool.upsert(AccountRuntimeSnapshot(**data))
    return pool


def _pool_from_job(job: DeviceRpaJob) -> Any:
    if job.pool_snapshots:
        return deserialize_account_pool(job.pool_snapshots)
    cfg = load_scheduling_config(job.config_path or None)
    from wechat_channel_live.scheduler_runner import build_account_pool

    return build_account_pool(cfg)


def _finish_rpa_device_report(device_id: str, report: dict) -> dict:
    """RPA 正常结束：未执行真机退场时保持 Appium/直播间连接，供下轮续发。"""
    if report.get("exit_live_room") is None:
        logger.info(
            "[调度决策][RPA] device=%s 本轮完成，保持直播间连接（不关闭 Appium）",
            device_id,
        )
        report["session_kept"] = True
    return report


def _empty_device_report(job: DeviceRpaJob) -> dict:
    return {
        "device_id": job.device_id,
        "account_ids": job.account_ids,
        "artifacts": None,
        "navigation_ok": None,
        "participation_gates": [],
        "behavior_a": [{"note": "本设备无分配任务"}],
        "behavior_a_exec": [],
        "behavior_b": [],
        "behavior_b_exec": [],
        "behavior_c": [],
        "behavior_c_exec": [],
        "account_policy_events": [],
        "exit_live_room": None,
    }


def serialize_assignment(assignment: Any) -> Dict[str, Any]:
    return {
        "account_id": assignment.account.id,
        "room_id": assignment.room.id,
        "room_name": getattr(assignment.room, "name", "") or assignment.room.id,
        "room_demand_score": float(getattr(assignment, "room_demand_score", 0.0)),
        "participation_prob": float(getattr(assignment, "participation_prob", 0.0)),
        "continuation": bool(getattr(assignment, "continuation", False)),
    }


def _assignments_for_device(assignments: List[Any], device: DeviceConfig) -> List[Any]:
    allowed = set(device.account_ids)
    return [a for a in assignments if a.account.id in allowed]


def _behavior_report_keys(behavior_kind: str) -> tuple[str, str]:
    if behavior_kind == "behavior_c":
        return "behavior_c", "behavior_c_exec"
    if behavior_kind == "behavior_b":
        return "behavior_b", "behavior_b_exec"
    return "behavior_a", "behavior_a_exec"


def _record_phase_to_report(
    device_report: dict,
    phase: Any,
    assignment: Dict[str, Any],
    room_id: str,
) -> tuple[str, str]:
    from wechat_channel_live.behavior_planning import BehaviorPhaseResult

    assert isinstance(phase, BehaviorPhaseResult)
    report_key, exec_key = _behavior_report_keys(phase.behavior_kind)
    device_report[report_key].append(
        {
            "assignment": {
                "account_id": assignment["account_id"],
                "room_id": room_id,
                "participation_prob": assignment.get("participation_prob"),
            },
            "behavior": phase.behavior_kind,
            "action": phase.plan.action.value,
            "text": phase.plan.text,
            "reason": phase.plan.reason_trace,
            "delay": phase.plan.delay_before_execute_sec,
            "p_hit": phase.p_hit,
            "p_roll": round(phase.p_roll, 4),
            "participation_prob": round(phase.participation_prob, 4),
        }
    )
    return report_key, exec_key


def prepare_device_rpa_assignments(
    assignments: List[Dict[str, Any]],
    participation_gates: Optional[List[Dict[str, Any]]] = None,
) -> tuple[List[Dict[str, Any]], List[dict]]:
    """
    准备设备 RPA 任务列表：不再用「整段 RPA 一次 P」过滤。

    行为 A/B/C 在进房后各自按共用 P 独立掷骰（见 ``plan_behavior_abc_sequence``）。
    ``participation_gates`` 若由主进程传入则原样写入报告（兼容旧字段）。
    """
    if participation_gates is not None:
        return list(assignments), list(participation_gates)
    return list(assignments), []


def split_assignments_by_participation_gates(
    assignments: List[Dict[str, Any]],
    participation_gates: Optional[List[Dict[str, Any]]] = None,
) -> tuple[List[Dict[str, Any]], List[dict]]:
    """兼容旧名：等价于 ``prepare_device_rpa_assignments``。"""
    return prepare_device_rpa_assignments(assignments, participation_gates)


def _limit_assignments_for_device(
    assignments: List[Dict[str, Any]],
    cfg: SchedulingConfig,
    rpa_cfg: RpaConcurrencyConfig,
) -> List[Dict[str, Any]]:
    if not assignments:
        return assignments

    if not rpa_cfg.multi_room_per_device:
        target_room = _resolve_live_room_search_name(assignments, cfg)
        filtered = [a for a in assignments if (a.get("room_name") or a["room_id"]) == target_room]
        if not filtered and target_room:
            filtered = [
                a
                for a in assignments
                if target_room in (a.get("room_name") or "") or target_room == a["room_id"]
            ]
        assignments = filtered or assignments[:1]
    else:
        max_rooms = rpa_cfg.max_rooms_per_device_per_cycle
        if max_rooms > 0:
            by_room: Dict[str, List[Dict[str, Any]]] = {}
            for item in assignments:
                by_room.setdefault(item["room_id"], []).append(item)
            room_order = sorted(
                by_room.keys(),
                key=lambda rid: max(float(x.get("room_demand_score", 0.0)) for x in by_room[rid]),
                reverse=True,
            )
            limited: List[Dict[str, Any]] = []
            for rid in room_order[:max_rooms]:
                limited.extend(by_room[rid])
            assignments = limited

    return assignments


def build_device_rpa_jobs(
    cfg: SchedulingConfig,
    core: Dict[str, Any],
    out_dir: Path,
    *,
    execute_plan: bool,
    config_path: str = "",
    participation_gates: Optional[List[Dict[str, Any]]] = None,
) -> List[DeviceRpaJob]:
    rpa_cfg = build_rpa_concurrency_config(cfg)
    cycle = core["cycle"]
    room_scores = {k: float(v) for k, v in core["room_scores"].items()}
    jobs: List[DeviceRpaJob] = []
    devs = active_devices(cfg)
    pool = core.get("pool")
    pool_snapshots = serialize_account_pool_snapshots(pool) if pool is not None else None
    concurrent = rpa_cfg.concurrent_devices and len(devs) > 1
    stagger_step = (
        max(rpa_cfg.device_startup_stagger_sec, rpa_cfg.concurrent_min_stagger_sec)
        if concurrent
        else rpa_cfg.device_startup_stagger_sec
    )

    for index, device in enumerate(devs):
        device_assignments = _assignments_for_device(cycle.assignments, device)
        serialized = [serialize_assignment(a) for a in device_assignments]
        system_port = device.system_port if device.system_port is not None else 8200 + index
        appium_port = resolve_device_appium_port(device, index, rpa_cfg, concurrent=concurrent)
        jobs.append(
            DeviceRpaJob(
                device_id=device.device_id,
                account_ids=list(device.account_ids),
                assignments=serialized,
                room_scores=room_scores,
                out_dir=str(out_dir),
                execute_plan=execute_plan,
                config_path=config_path,
                startup_delay_sec=float(index) * stagger_step,
                appium_host=device.appium_host,
                appium_port=appium_port,
                system_port=system_port,
                device_index=index,
                appium_auto_start_server=not concurrent,
                multi_room_per_device=rpa_cfg.multi_room_per_device,
                max_rooms_per_device_per_cycle=rpa_cfg.max_rooms_per_device_per_cycle,
                participation_gates=participation_gates,
                pool_snapshots=pool_snapshots,
            )
        )
    return jobs


def run_device_rpa_job(job: DeviceRpaJob) -> dict:
    """设备 RPA 入口（可在子进程中调用，拥有独立 Appium session）。"""
    if not job.assignments:
        from wechat_channel_live.exit_scheduler import list_due_pending_exit_accounts

        pool = _pool_from_job(job)
        due_exit = set(list_due_pending_exit_accounts(pool)) & set(job.account_ids)
        if not due_exit:
            logger.info(
                "[调度决策][RPA] device=%s 无分配且无到期退场，跳过",
                job.device_id,
            )
            return _empty_device_report(job)
        logger.info(
            "[调度决策][RPA] device=%s 无分配但有到期退场 %s，仅执行退场",
            job.device_id,
            ",".join(sorted(due_exit)),
        )

    if job.startup_delay_sec > 0:
        time.sleep(job.startup_delay_sec)

    cfg = load_scheduling_config(job.config_path or None)
    rpa_cfg = build_rpa_concurrency_config(cfg)
    rpa_cfg = replace(
        rpa_cfg,
        multi_room_per_device=job.multi_room_per_device,
        max_rooms_per_device_per_cycle=job.max_rooms_per_device_per_cycle,
    )
    device = next((d for d in cfg.devices if d.device_id == job.device_id), None)
    if device is None:
        device = DeviceConfig(device_id=job.device_id, account_ids=list(job.account_ids))

    pool = _pool_from_job(job)
    return _run_rpa_on_device_impl(
        device,
        cfg,
        job.assignments,
        job.room_scores,
        Path(job.out_dir),
        execute_plan=job.execute_plan,
        rpa_cfg=rpa_cfg,
        pool=pool,
        appium_host=job.appium_host,
        appium_port=job.appium_port,
        system_port=job.system_port,
        appium_auto_start_server=job.appium_auto_start_server,
        participation_gates=job.participation_gates,
    )


def run_rpa_on_device(
    device: DeviceConfig,
    cfg: SchedulingConfig,
    core: Dict[str, Any],
    out_dir: Path,
    *,
    execute_plan: bool,
    rpa_cfg: Optional[RpaConcurrencyConfig] = None,
    startup_delay_sec: float = 0.0,
    participation_gates: Optional[List[Dict[str, Any]]] = None,
) -> dict:
    """主进程内单设备 RPA（串行模式）。"""
    if startup_delay_sec > 0:
        time.sleep(startup_delay_sec)

    rpa_cfg = rpa_cfg or build_rpa_concurrency_config(cfg)
    cycle = core["cycle"]
    device_assignments = _assignments_for_device(cycle.assignments, device)
    serialized = [serialize_assignment(a) for a in device_assignments]
    room_scores = {k: float(v) for k, v in core["room_scores"].items()}

    from wechat_channel_live.behavior_a import BehaviorAEngine

    a_engine = core.get("engine")
    b_engine = core.get("b_engine")
    c_engine = core.get("c_engine")
    topic_store = core.get("topic_store")
    comment_store = core.get("comment_store")
    if a_engine is None or b_engine is None or c_engine is None:
        from wechat_channel_live.scheduler_runner import build_behavior_engines

        strategy_cfg = core.get("strategy_cfg") or core.get("participation_cfg")
        a_engine, b_engine, c_engine, _, _, _, _ = build_behavior_engines(cfg, strategy_cfg)

    return _run_rpa_on_device_impl(
        device,
        cfg,
        serialized,
        room_scores,
        out_dir,
        execute_plan=execute_plan,
        rpa_cfg=rpa_cfg,
        engine=a_engine,
        b_engine=b_engine,
        c_engine=c_engine,
        topic_store=topic_store,
        comment_store=comment_store,
        pool=core.get("pool"),
        appium_host=device.appium_host,
        appium_port=device.appium_port,
        system_port=device.system_port if device.system_port is not None else 8200,
        appium_auto_start_server=True,
        participation_gates=participation_gates,
    )


def _run_rpa_on_device_impl(
    device: DeviceConfig,
    cfg: SchedulingConfig,
    device_assignments: List[Dict[str, Any]],
    room_scores: Dict[str, float],
    out_dir: Path,
    *,
    execute_plan: bool,
    rpa_cfg: RpaConcurrencyConfig,
    engine: Any = None,
    b_engine: Any = None,
    c_engine: Any = None,
    topic_store: Any = None,
    comment_store: Any = None,
    pool: Any = None,
    appium_host: str = "",
    appium_port: Optional[int] = None,
    system_port: Optional[int] = None,
    appium_auto_start_server: bool = True,
    participation_gates: Optional[List[Dict[str, Any]]] = None,
) -> dict:
    from auto_engine_client.api.appium.automator import (
        engine_appium,
        get_display_height,
        get_display_width,
    )
    from auto_engine_client.cloud_engine_context import logger as engine_logger

    from wechat_channel_live.account_policy_enforcement import (
        mark_account_enter_room,
        record_successful_message,
    )
    from wechat_channel_live.exit_scheduler import (
        execute_due_live_room_exits_for_device,
        list_due_pending_exit_accounts,
    )
    from wechat_channel_live.behavior_a import BehaviorAActionKind, BehaviorAEngine
    from wechat_channel_live.behavior_planning import (
        behavior_kind_label,
        log_device_behavior_summary,
        log_rpa_behavior_decision,
        mark_behavior_b_topic_responded,
        mark_behavior_c_comment_responded,
        plan_behavior_a_phase,
        plan_behavior_b_phase,
        plan_behavior_c_phase,
    )
    from wechat_channel_live.models import BehaviorAContext, LiveRoomRuntimeSnapshot
    from wechat_channel_live.scheduling_config import build_behavior_b_config, build_behavior_c_config
    from wechat_channel_live.session_timing import (
        sample_enter_delay_sec,
        sample_first_speak_delay_sec,
    )
    from wechat_channel_live.rpa.appium_behavior_executor import (
        AppiumBehaviorAExecutor,
        execute_behavior_a_plan,
    )
    from wechat_channel_live.rpa.appium_bootstrap import (
        bootstrap_appium_for_exit,
        bootstrap_appium_to_live_search,
        enter_live_room_from_search,
        switch_wechat_instance_and_bootstrap,
    )
    from wechat_channel_live.rpa.ui_capture import capture_screen_and_hierarchy
    from wechat_channel_live.rpa.wechat_channels_nav import WeChatChannelsNav
    from wechat_channel_live.scheduler_runner import build_account_pool
    from wechat_channel_live.wechat_identity import (
        apply_instance_to_ui,
        resolve_account_wechat_instance_by_id,
    )

    ui = build_wechat_live_ui(cfg, device)
    send_initial_message = resolve_send_initial_message(cfg, rpa_cfg=rpa_cfg)

    device_report: dict = {
        "device_id": device.device_id,
        "account_ids": device.account_ids,
        "artifacts": None,
        "navigation_ok": None,
        "participation_gates": [],
        "behavior_a": [],
        "behavior_a_exec": [],
        "behavior_b": [],
        "behavior_b_exec": [],
        "behavior_c": [],
        "behavior_c_exec": [],
        "account_policy_events": [],
        "exit_live_room": None,
    }

    if pool is None:
        pool = build_account_pool(cfg)
    policy = build_account_policy_config(cfg)

    due_exit_accounts = set(list_due_pending_exit_accounts(pool)) & set(device.account_ids)
    exit_only = not device_assignments and bool(due_exit_accounts)

    if not device_assignments and not exit_only:
        logger.info(
            "[调度决策][RPA] device=%s 无分配且无到期退场，跳过",
            device.device_id,
        )
        device_report["behavior_a"] = [{"note": "本设备无分配任务"}]
        return device_report

    if exit_only:
        rpa_assignments: List[Dict[str, Any]] = []
        device_participation_gates: List[dict] = []
        logger.info(
            "[调度决策][RPA] device=%s 无分配但有到期退场 %s，仅执行退场",
            device.device_id,
            ",".join(sorted(due_exit_accounts)),
        )
    else:
        rpa_assignments, device_participation_gates = prepare_device_rpa_assignments(
            device_assignments,
            participation_gates,
        )
        device_report["participation_gates"] = device_participation_gates
        rpa_assignments = _limit_assignments_for_device(rpa_assignments, cfg, rpa_cfg)

        if not rpa_assignments:
            logger.info(
                "[调度决策][RPA] device=%s 无有效分配任务，跳过 Appium",
                device.device_id,
            )
            device_report["rpa_skipped"] = "no_assignments"
            return device_report

        logger.info(
            "[调度决策][RPA] device=%s 分配 %d 条，启动 Appium（A→B→C 各自掷P 多直播间=%s execute_plan=%s）",
            device.device_id,
            len(rpa_assignments),
            rpa_cfg.multi_room_per_device,
            execute_plan,
        )

    behavior_cfg = build_behavior_a_config(cfg)
    behavior_b_cfg = build_behavior_b_config(cfg)
    behavior_c_cfg = build_behavior_c_config(cfg)
    if engine is None or b_engine is None or c_engine is None:
        from wechat_channel_live.scheduler_runner import build_behavior_engines

        strategy_cfg = None
        try:
            from wechat_channel_live.scheduler_runner import _load_strategy_config

            strategy_cfg = _load_strategy_config(cfg)
        except Exception:
            pass
        built_a, built_b, built_c, behavior_cfg, behavior_b_cfg, behavior_c_cfg, _ = build_behavior_engines(
            cfg, strategy_cfg
        )
        engine = engine or built_a
        b_engine = b_engine or built_b
        c_engine = c_engine or built_c
    if topic_store is None:
        from wechat_channel_live.behavior_b_topic import BehaviorBTopicStore

        topic_store = BehaviorBTopicStore()
    if comment_store is None:
        from wechat_channel_live.behavior_c_comment import BehaviorCCommentStore

        comment_store = BehaviorCCommentStore()

    devs = active_devices(cfg)
    concurrent = rpa_cfg.concurrent_devices and len(devs) > 1
    device_index = next(
        (i for i, d in enumerate(devs) if d.device_id == device.device_id),
        0,
    )
    bootstrap_kwargs = resolve_appium_connect_kwargs(
        device,
        index=device_index,
        auto_start_server=appium_auto_start_server,
        check_plugin=False,
        rpa_cfg=rpa_cfg,
        concurrent=concurrent,
    )
    if appium_host:
        bootstrap_kwargs["host"] = appium_host
    if appium_port is not None:
        bootstrap_kwargs["port"] = int(appium_port)
    if system_port is not None:
        bootstrap_kwargs["system_port"] = system_port
    def _account_already_in_room(account_id: str, room_id: str) -> bool:
        snap = pool.get_runtime_snapshot(account_id)
        return snap is not None and snap.active_room_id == room_id

    need_full_enter = (
        any(
            not _account_already_in_room(a["account_id"], a["room_id"])
            for a in rpa_assignments
        )
        if rpa_assignments
        else False
    )
    for assignment in rpa_assignments:
        snap = pool.get_runtime_snapshot(assignment["account_id"])
        logger.info(
            "[调度决策][RPA] device=%s 账号=%s 在场状态 active_room=%s 分配room=%s continuation=%s",
            device.device_id,
            assignment["account_id"],
            snap.active_room_id if snap else None,
            assignment["room_id"],
            assignment.get("continuation"),
        )

    if due_exit_accounts:
        logger.info(
            "[调度决策][退场] device=%s 账号 %s 计划退场已到期，"
            "bootstrap_appium_for_exit（不启动微信、不导航）",
            device.device_id,
            ",".join(sorted(due_exit_accounts)),
        )
        bootstrap_account_id = sorted(due_exit_accounts)[0]
        active_instance = resolve_account_wechat_instance_by_id(
            cfg, device, ui, bootstrap_account_id
        )
        ui = apply_instance_to_ui(ui, active_instance)
        bootstrap_kwargs["wechat_instance"] = active_instance
        logger.info(
            "[wechat_identity] device=%s 退场 bootstrap account=%s %s",
            device.device_id,
            bootstrap_account_id,
            active_instance.to_log_label(),
        )
        resolved_device = bootstrap_appium_for_exit(ui, **bootstrap_kwargs)
    else:
        bootstrap_account_id = (
            str(rpa_assignments[0]["account_id"])
            if rpa_assignments
            else (device.account_ids[0] if device.account_ids else "")
        )
        active_instance = resolve_account_wechat_instance_by_id(
            cfg, device, ui, bootstrap_account_id
        )
        ui = apply_instance_to_ui(ui, active_instance)
        bootstrap_kwargs["wechat_instance"] = active_instance
        resume_in_live_room = bool(rpa_assignments) and not need_full_enter
        logger.info(
            "[调度决策][RPA] device=%s need_full_enter=%s resume_in_live_room=%s wechat=%s",
            device.device_id,
            need_full_enter,
            resume_in_live_room,
            active_instance.to_log_label(),
        )
        bootstrap_kwargs["navigate_to_live_search"] = not resume_in_live_room
        bootstrap_kwargs["resume_in_live_room"] = resume_in_live_room
        if resume_in_live_room:
            logger.info(
                "[调度决策][RPA] device=%s 账号池记录已在直播间，续接会话（不重启微信、不进房）",
                device.device_id,
            )
        elif not need_full_enter:
            logger.info(
                "[调度决策][RPA] device=%s 本周期分配均已在对应直播间，跳过导航到搜索页",
                device.device_id,
            )
        logger.info(
            "[wechat_identity] device=%s 初始 bootstrap account=%s %s",
            device.device_id,
            bootstrap_account_id,
            active_instance.to_log_label(),
        )
        resolved_device = bootstrap_appium_to_live_search(ui, **bootstrap_kwargs)
    try:
        exit_releases = execute_due_live_room_exits_for_device(
            pool,
            policy,
            ui,
            device.account_ids,
            wait_pending=False,
            device_id=device.device_id,
        )
        for release in exit_releases:
            device_report["account_policy_events"].append(
                {"type": "release", **release}
            )
        if exit_releases or exit_only:
            if exit_releases:
                first_exit = exit_releases[0].get("exit_live_room") or {"ok": True}
                device_report["exit_live_room"] = first_exit
                logger.info(
                    "[调度决策][退场] device=%s 已完成 %d 个计划退场，跳过本轮 RPA 行为",
                    device.device_id,
                    len(exit_releases),
                )
            return _finish_rpa_device_report(device.device_id, device_report)

        if not rpa_assignments:
            return _finish_rpa_device_report(device.device_id, device_report)

        try:
            w, h = get_display_width(), get_display_height()
            engine_logger.info("device=%s display=%sx%s", device.device_id, w, h)
        except Exception as e:
            engine_logger.warning("get_display_* failed device=%s: %s", device.device_id, e)

        nav = WeChatChannelsNav(ui, engine_appium.driver)
        device_out = out_dir / device.device_id
        device_out.mkdir(parents=True, exist_ok=True)

        switch_bootstrap_kwargs = {
            k: v
            for k, v in bootstrap_kwargs.items()
            if k not in ("navigate_to_live_search", "resume_in_live_room", "wechat_instance", "device")
        }

        rooms_seen: set[str] = set()
        from datetime import datetime as _dt
        from wechat_channel_live.scheduling_config import resolve_timeline_layout
        from wechat_channel_live.timeline_daily import timeline_scope

        _timeline_layout = resolve_timeline_layout(cfg)

        for assignment in rpa_assignments:
            room_id = assignment["room_id"]
            room_name = (assignment.get("room_name") or room_id).strip()
            assignment_instance = resolve_account_wechat_instance_by_id(
                cfg, device, ui, assignment["account_id"]
            )
            if not active_instance.matches(assignment_instance):
                snap_switch = pool.get_runtime_snapshot(assignment["account_id"])
                already_in_for_switch = (
                    snap_switch is not None and snap_switch.active_room_id == room_id
                )
                logger.info(
                    "[wechat_identity] device=%s 账号=%s 切换 %s -> %s",
                    device.device_id,
                    assignment["account_id"],
                    active_instance.to_log_label(),
                    assignment_instance.to_log_label(),
                )
                resolved_device = switch_wechat_instance_and_bootstrap(
                    ui,
                    device=resolved_device,
                    wechat_instance=assignment_instance,
                    navigate_to_live_search=not already_in_for_switch,
                    resume_in_live_room=already_in_for_switch,
                    **switch_bootstrap_kwargs,
                )
                active_instance = assignment_instance
                ui = apply_instance_to_ui(ui, active_instance)
                nav = WeChatChannelsNav(ui, engine_appium.driver)

            fallback_room = resolve_live_room_search_name(rpa_assignments, cfg)
            search_name = room_name or fallback_room
            if not search_name:
                logger.warning(
                    "[调度决策][RPA] device=%s 账号=%s 直播间=%s 无搜索词，跳过进房",
                    device.device_id,
                    assignment["account_id"],
                    room_id,
                )
                continue

            score = float(room_scores.get(room_id, assignment.get("room_demand_score", 0.0)))
            snap_before = pool.get_runtime_snapshot(assignment["account_id"])
            already_in_room = (
                snap_before is not None and snap_before.active_room_id == room_id
            )
            _path = (
                "continuation"
                if assignment.get("continuation")
                else ("resume" if already_in_room else "cold_enter")
            )
            _hist_enter: _dt | None = None
            if (
                already_in_room
                and snap_before is not None
                and snap_before.session_entered_at is not None
            ):
                _hist_enter = _dt.fromtimestamp(
                    snap_before.session_entered_at
                ).astimezone()

            with timeline_scope(
                device_id=device.device_id,
                account_id=assignment["account_id"],
                room_id=room_id,
                path=_path,
                continuation=bool(assignment.get("continuation")),
                session_enter_at=_hist_enter,
                layout=_timeline_layout,
            ):

                if room_id not in rooms_seen and not already_in_room:
                    enter_delay = sample_enter_delay_sec(behavior_cfg)
                    if enter_delay > 0:
                        time.sleep(enter_delay)
                    logger.info(
                        "[调度决策][RPA] device=%s 进房 room=%s 搜索词=%s",
                        device.device_id,
                        room_id,
                        search_name,
                    )
                    from wechat_channel_live.live_comment import LiveCommentRequest, LiveCommentScene

                    first_speak_delay = None
                    if send_initial_message:
                        first_speak_delay = sample_first_speak_delay_sec(behavior_cfg)

                    assignment_ui = with_live_room_search(ui, search_name)
                    enter_live_room_from_search(
                        assignment_ui,
                        resolved_device,
                        search_name,
                        send_initial_message=send_initial_message,
                        first_speak_delay_sec=first_speak_delay,
                        comment_request=LiveCommentRequest(
                            scene=LiveCommentScene.ON_ENTER_ROOM,
                            room_id=room_id,
                            live_id=room_id,
                            account_id=assignment["account_id"],
                            room_name=search_name,
                        ),
                    )
                    if snap_before is None or snap_before.active_room_id != room_id:
                        mark_account_enter_room(
                            pool,
                            assignment["account_id"],
                            room_id,
                            demand_score=score,
                            policy=policy,
                        )
                        device_report["account_policy_events"].append(
                            {
                                "type": "enter",
                                "account_id": assignment["account_id"],
                                "room_id": room_id,
                                "demand_score": score,
                            }
                        )
                    rooms_seen.add(room_id)
                    device_report["navigation_ok"] = True
                    if device_report["artifacts"] is None:
                        meta = capture_screen_and_hierarchy(
                            device_out,
                            prefix=f"wechat_live_{device.device_id}",
                            device_id=device.device_id,
                        )
                        device_report["artifacts"] = meta
                elif already_in_room:
                    logger.info(
                        "[调度决策][RPA] device=%s 账号=%s 已在直播间 %s，跳过进房",
                        device.device_id,
                        assignment["account_id"],
                        room_id,
                    )
                    rooms_seen.add(room_id)
                    device_report["navigation_ok"] = True

                snap = pool.get_runtime_snapshot(assignment["account_id"])
                if snap is None:
                    continue
                ctx = BehaviorAContext(
                    room=LiveRoomRuntimeSnapshot(
                        room_id=room_id,
                        demand_score=score,
                        danmu_density_metric=0.0,
                        like_rate_5m=0.0,
                    ),
                    account=snap,
                )
                def _refresh_ctx() -> BehaviorAContext:
                    s = pool.get_runtime_snapshot(assignment["account_id"])
                    if s is None:
                        return ctx
                    return BehaviorAContext(
                        room=LiveRoomRuntimeSnapshot(
                            room_id=room_id,
                            demand_score=score,
                            danmu_density_metric=0.0,
                            like_rate_5m=0.0,
                        ),
                        account=s,
                    )

                def _run_phase(phase: Any, *, phase_order: str, ignore_min_gap: bool = False) -> None:
                    plan = phase.plan
                    behavior_kind = phase.behavior_kind
                    active_engine = phase.engine
                    log_rpa_behavior_decision(
                        account_id=assignment["account_id"],
                        room_id=room_id,
                        room_name=room_name,
                        behavior_kind=behavior_kind,
                        plan=plan,
                        continuation=bool(assignment.get("continuation")),
                        execute_plan=execute_plan,
                        device_id=device.device_id,
                        p_hit=phase.p_hit,
                        p_roll=phase.p_roll,
                        participation_prob=phase.participation_prob,
                        phase_order=phase_order,
                    )
                    _, exec_key = _record_phase_to_report(device_report, phase, assignment, room_id)

                    if not execute_plan:
                        logger.info(
                            "[调度决策][RPA][行为执行] 账号=%s 仅计划 %s action=%s text=%r",
                            assignment["account_id"],
                            behavior_kind_label(behavior_kind),
                            plan.action.value,
                            plan.text,
                        )
                        device_report[exec_key].append(
                            {"account_id": assignment["account_id"], "skipped": "未加 --execute-plan"}
                        )
                        return

                    ok = False
                    if plan.action == BehaviorAActionKind.TEXT_COMMENT and plan.text:
                        if ui.live_comment_edit_hint:
                            executor = AppiumBehaviorAExecutor(ui=ui, nav=nav)
                            ok = execute_behavior_a_plan(
                                executor,
                                plan,
                                room_id=room_id,
                                account_id=assignment["account_id"],
                                delay=True,
                                behavior_kind=behavior_kind,
                            )
                        elif ui.live_message_send is not None:
                            if plan.delay_before_execute_sec > 0:
                                time.sleep(plan.delay_before_execute_sec)
                            from wechat_channel_live.rpa.appium_bootstrap import send_live_comment_in_room

                            ok = send_live_comment_in_room(
                                ui,
                                resolved_device,
                                text=plan.text,
                                behavior_kind=behavior_kind,
                            )
                        else:
                            logger.warning(
                                "[调度决策][RPA][行为执行] 账号=%s 跳过发评：未配置 live_comment_edit_hint 或 live_message_send",
                                assignment["account_id"],
                            )
                    elif plan.action != BehaviorAActionKind.NONE:
                        logger.warning(
                            "[调度决策][RPA][行为执行] 账号=%s 跳过不支持的 action=%s",
                            assignment["account_id"],
                            plan.action.value,
                        )
                    else:
                        ok = True

                    phase.executed = True
                    phase.ok = ok
                    if plan.action != BehaviorAActionKind.NONE:
                        logger.info(
                            "[调度决策][RPA][行为执行] 账号=%s 直播间=%s %s action=%s ok=%s",
                            assignment["account_id"],
                            room_id,
                            behavior_kind_label(behavior_kind),
                            plan.action.value,
                            ok,
                        )
                        device_report[exec_key].append(
                            {
                                "account_id": assignment["account_id"],
                                "ok": ok,
                                "plan_action": plan.action.value,
                                "behavior": behavior_kind,
                            }
                        )
                    if ok and plan.action == BehaviorAActionKind.TEXT_COMMENT and plan.text:
                        active_engine.confirm_text_used(ctx.room.room_id, plan.text)
                        if behavior_kind == "behavior_b":
                            mark_behavior_b_topic_responded(
                                topic_store=topic_store,
                                cfg=cfg,
                                b_cfg=behavior_b_cfg,
                                room_id=room_id,
                                account_id=assignment["account_id"],
                            )
                        elif behavior_kind == "behavior_c":
                            mark_behavior_c_comment_responded(
                                comment_store=comment_store,
                                cfg=cfg,
                                c_cfg=behavior_c_cfg,
                                room_id=room_id,
                                account_id=assignment["account_id"],
                            )
                        record_successful_message(pool, assignment["account_id"], policy)
                        device_report["account_policy_events"].append(
                            {"type": "message", "account_id": assignment["account_id"]}
                        )

                aid = assignment["account_id"]
                phase_a = plan_behavior_a_phase(
                    ctx=ctx,
                    assignment=assignment,
                    a_engine=engine,
                    account_id=aid,
                    room_name=room_name,
                )
                _run_phase(phase_a, phase_order="1/3-A")
                ctx = _refresh_ctx()

                phase_b = plan_behavior_b_phase(
                    ctx=ctx,
                    assignment=assignment,
                    b_engine=b_engine,
                    b_cfg=behavior_b_cfg,
                    topic_store=topic_store,
                    cfg=cfg,
                    ignore_min_gap=True,
                    account_id=aid,
                    room_name=room_name,
                )
                _run_phase(phase_b, phase_order="2/3-B")
                ctx = _refresh_ctx()

                phase_c = plan_behavior_c_phase(
                    ctx=ctx,
                    assignment=assignment,
                    c_engine=c_engine,
                    c_cfg=behavior_c_cfg,
                    comment_store=comment_store,
                    cfg=cfg,
                    ignore_min_gap=True,
                    account_id=aid,
                    room_name=room_name,
                )
                _run_phase(phase_c, phase_order="3/3-C")
            # timeline_scope 在 with 结束时写入当日 timeline_YYYY-MM-DD.txt
    except Exception as e:
        logger.exception(
            "[调度决策][RPA] device=%s 执行异常: %s",
            device.device_id,
            e,
        )
        device_report["error"] = str(e)

    if device_report.get("behavior_a") or device_report.get("behavior_b") or device_report.get("behavior_c"):
        log_device_behavior_summary(device.device_id, device_report)

    return _finish_rpa_device_report(device.device_id, device_report)



