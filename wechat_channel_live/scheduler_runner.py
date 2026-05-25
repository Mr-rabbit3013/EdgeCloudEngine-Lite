# -*- coding: utf-8 -*-
"""调度核心：Redis 直播间发现、打分、分配与循环。"""

from __future__ import annotations

import json
import logging
import time
from dataclasses import fields, replace
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from wechat_channel_live.scheduling_config import RoomConfig, SchedulingConfig, build_scheduler_loop_config, device_for_account

logger = logging.getLogger(__name__)


def _load_strategy_config(cfg: SchedulingConfig) -> Any:
    from wechat_channel_live.config import parse_scheduling_strategy_config

    raw = cfg.scheduling_strategy or cfg.participation_probability or None
    return parse_scheduling_strategy_config(raw)


def _parse_redis_metrics_config(raw: Dict[str, Any]) -> Any:
    from wechat_channel_live.config import RedisMetricsConfig

    base = RedisMetricsConfig()
    if not raw:
        return base
    kwargs: Dict[str, Any] = {}
    if "enabled" in raw:
        kwargs["enabled"] = bool(raw["enabled"])
    if raw.get("host"):
        kwargs["host"] = str(raw["host"])
    if raw.get("port") is not None:
        kwargs["port"] = int(raw["port"])
    if raw.get("password") is not None:
        kwargs["password"] = str(raw["password"])
    if raw.get("db") is not None:
        kwargs["db"] = int(raw["db"])
    if raw.get("key_template"):
        kwargs["key_template"] = str(raw["key_template"])
    if raw.get("storage") in ("hash", "json"):
        kwargs["storage"] = str(raw["storage"])
    if raw.get("socket_timeout_sec") is not None:
        kwargs["socket_timeout_sec"] = float(raw["socket_timeout_sec"])
    return replace(base, **kwargs)


def apply_wechat_ui_overrides(ui: Any, overrides: Dict[str, Any]) -> Any:
    if not overrides:
        return ui
    allowed = {f.name for f in fields(ui)}
    kwargs: Dict[str, Any] = {}
    for key, value in overrides.items():
        if key not in allowed:
            continue
        if key.endswith("_coordinate") and isinstance(value, list) and len(value) == 2:
            kwargs[key] = (int(value[0]), int(value[1]))
        else:
            kwargs[key] = value
    return replace(ui, **kwargs)


def build_account_pool(cfg: SchedulingConfig) -> Any:
    from wechat_channel_live.account_pool import AccountPool
    from wechat_channel_live.models import AccountHealth, AccountRuntimeSnapshot
    from wechat_channel_live.scheduling_config import build_account_policy_config

    policy = build_account_policy_config(cfg)
    pool = AccountPool()
    for a in cfg.accounts:
        pool.upsert(
            AccountRuntimeSnapshot(
                account_id=a.account_id,
                display_nickname=a.display_nickname,
                health=AccountHealth.NORMAL,
                room_enter_count=a.room_enter_count,
                already_following_anchor=a.already_following_anchor,
                seconds_since_last_message_global=a.seconds_since_last_message_global,
                daily_message_cap=a.max_messages_per_day or policy.max_messages_per_day,
                session_message_cap=a.max_messages_per_session or policy.max_messages_per_session,
                max_presence_minutes=a.max_presence_minutes or policy.max_presence_minutes,
            )
        )
    return pool


def resolve_metrics_source(cfg: SchedulingConfig) -> str:
    if cfg.metrics_source == "auto_live":
        return "auto_live"
    if cfg.metrics_source == "redis":
        return "redis"
    if cfg.metrics_source == "inline":
        return "inline"
    if cfg.auto_live and cfg.auto_live.get("enabled", True):
        return "auto_live"
    if cfg.redis and cfg.redis.get("enabled", True):
        return "redis"
    return "inline"


def _build_auto_live_redis_config(cfg: SchedulingConfig) -> Any:
    from wechat_channel_live.collector_auto_live_redis import parse_auto_live_redis_config

    merged = dict(cfg.auto_live)
    if not merged and cfg.redis:
        merged = {
            "enabled": cfg.redis.get("enabled", True),
            "host": cfg.redis.get("host"),
            "port": cfg.redis.get("port"),
            "password": cfg.redis.get("password"),
            "db": cfg.redis.get("db"),
        }
    return parse_auto_live_redis_config(merged)


def _room_overrides_by_id(cfg: SchedulingConfig) -> Dict[str, RoomConfig]:
    return {r.id: r for r in cfg.rooms}


def discover_and_build_scheduling_inputs(
    cfg: SchedulingConfig,
    *,
    active_counts: Optional[Dict[str, int]] = None,
    prev_cumulative_by_live: Optional[Dict[str, Dict[str, int]]] = None,
    interval_sec: float = 300.0,
) -> Tuple[List[Any], Dict[str, Dict[str, int]], List[Any]]:
    from wechat_channel_live.collector_auto_live_redis import (
        AutoLiveRoomRecord,
        fetch_live_rooms_from_redis,
        fetch_room_metrics_snapshots,
    )
    from wechat_channel_live.interfaces import LiveMetricsSnapshot
    from wechat_channel_live.models import LiveRoom
    from wechat_channel_live.scheduling_engine import LiveRoomSchedulingInput

    active_counts = active_counts or {}
    auto_cfg = _build_auto_live_redis_config(cfg)
    live_records: List[AutoLiveRoomRecord] = fetch_live_rooms_from_redis(auto_cfg)
    overrides = _room_overrides_by_id(cfg)
    default_target = cfg.max_accounts_per_room

    live_ids = [r.live_id for r in live_records]
    snapshots, new_cumulative = fetch_room_metrics_snapshots(
        live_ids,
        auto_cfg,
        prev_cumulative_by_live=prev_cumulative_by_live,
        interval_sec=interval_sec,
    )

    out: List[LiveRoomSchedulingInput] = []
    for rec in live_records:
        override = overrides.get(rec.live_id) or overrides.get(rec.room_id)
        name = rec.live_room_name
        target = override.target_active_accounts if override else default_target
        current = override.current_active_accounts if override else active_counts.get(rec.live_id, 0)
        metrics = snapshots.get(rec.live_id) or LiveMetricsSnapshot(room_id=rec.live_id)
        out.append(
            LiveRoomSchedulingInput(
                room=LiveRoom(id=rec.live_id, name=name),
                metrics=metrics,
                current_active_accounts=current,
                target_active_accounts=target,
            )
        )
    return out, new_cumulative, live_records


def build_live_metrics_snapshot(
    room_id: str,
    metrics: Dict[str, Any],
    *,
    cfg: SchedulingConfig,
) -> Any:
    from wechat_channel_live.collector_channel_metrics import (
        fetch_live_metrics,
        fetch_live_metrics_placeholder,
    )
    from wechat_channel_live.collector_redis_metrics import redis_config_from_env
    from wechat_channel_live.interfaces import LiveMetricsSnapshot

    source = resolve_metrics_source(cfg)
    redis_cfg = redis_config_from_env(_parse_redis_metrics_config(cfg.redis))

    if source == "redis":
        base = fetch_live_metrics(room_id, redis_cfg=redis_cfg, use_redis=True)
    else:
        base = fetch_live_metrics_placeholder(room_id)

    if not metrics:
        return base

    return LiveMetricsSnapshot(
        room_id=room_id,
        avg_online_users=float(metrics.get("avg_online_users", base.avg_online_users)),
        comments_5m=int(metrics.get("comments_5m", base.comments_5m)),
        likes_5m=int(metrics.get("likes_5m", base.likes_5m)),
        comment_rate=float(metrics.get("comment_rate", base.comment_rate)),
        like_rate=float(metrics.get("like_rate", base.like_rate)),
        heat_total=float(metrics.get("heat_total", base.heat_total)),
        exposure_users=int(metrics.get("exposure_users", base.exposure_users)),
        new_follows_5m=int(metrics.get("new_follows_5m", base.new_follows_5m)),
    )


def build_scheduling_inputs(cfg: SchedulingConfig) -> List[Any]:
    from wechat_channel_live.models import LiveRoom
    from wechat_channel_live.scheduling_engine import LiveRoomSchedulingInput

    if resolve_metrics_source(cfg) == "auto_live":
        inputs, _, _ = discover_and_build_scheduling_inputs(cfg)
        return inputs

    out: List[LiveRoomSchedulingInput] = []
    for r in cfg.rooms:
        metrics = build_live_metrics_snapshot(r.id, r.metrics, cfg=cfg)
        out.append(
            LiveRoomSchedulingInput(
                room=LiveRoom(id=r.id, name=r.name),
                metrics=metrics,
                current_active_accounts=r.current_active_accounts,
                target_active_accounts=r.target_active_accounts,
            )
        )
    return out


def _format_cycle_report(
    core: Dict[str, Any],
    *,
    live_records: Optional[List[Any]] = None,
    cycle_index: int = 0,
) -> Dict[str, Any]:
    report: Dict[str, Any] = {
        "cycle_index": cycle_index,
        "ts": time.time(),
        "metrics_source": core["metrics_source"],
        "room_demand_scores": core["room_demand_scores"],
        "scheduling": core["scheduling"],
    }
    if live_records:
        report["live_rooms"] = [
            {
                "live_id": r.live_id,
                "room_id": r.room_id,
                "game_name": r.game_name,
                "txvideo_nickname": r.txvideo_nickname,
                "anchor_nickname": r.anchor_nickname,
                "live_description": r.live_description,
                "live_room_name": r.live_room_name,
            }
            for r in live_records
        ]
    if core.get("room_metrics_detail"):
        report["room_metrics_detail"] = core["room_metrics_detail"]
    return report


def log_cycle_summary(report: Dict[str, Any]) -> None:
    idx = report.get("cycle_index", 0)
    rooms = report.get("live_rooms") or []
    scores = report.get("room_demand_scores") or {}
    metrics_detail = report.get("room_metrics_detail") or {}
    scheduling = report.get("scheduling") or {}
    logger.info("[调度决策] ========== 调度周期 #%d ==========", idx)
    logger.info("[调度决策] 在线直播间: %d", len(rooms))
    for r in rooms:
        lid = r["live_id"]
        score = scores.get(lid, 0.0)
        md = metrics_detail.get(lid) or {}
        logger.info(
            "[调度决策]   - %s | %s | 需求分=%.2f | 在线=%.0f 评论5m=%.0f 点赞5m=%.0f "
            "评论率=%.6f 点赞率=%.6f",
            lid,
            r.get("live_room_name") or r.get("txvideo_nickname"),
            score,
            md.get("avg_online_users", 0),
            md.get("comments_5m", 0),
            md.get("likes_5m", 0),
            md.get("comment_rate", 0),
            md.get("like_rate", 0),
        )
    logger.info(
        "[调度决策] 分配结果: success=%s assignments=%d",
        scheduling.get("success"),
        len(scheduling.get("assignments") or []),
    )
    if scheduling.get("failure_reason"):
        logger.info("[调度决策]   原因: %s", scheduling["failure_reason"])
    for a in scheduling.get("assignments") or []:
        device_id = a.get("device_id") or "-"
        logger.info(
            "[调度决策]   → 账号 %s (%s) → 直播间 %s 设备 %s score=%.2f P=%.2f",
            a["account_id"],
            a["nickname"],
            a["room_id"],
            device_id,
            a["room_demand_score"],
            a["participation_prob"],
        )


# 兼容旧名
print_cycle_summary = log_cycle_summary


def run_auto_live_scheduler_cycle(
    cfg: SchedulingConfig,
    *,
    pool: Any,
    prev_cumulative_by_live: Dict[str, Dict[str, int]],
    cycle_index: int = 0,
    interval_sec: float = 300.0,
    prev_room_scores: Optional[Dict[str, float]] = None,
) -> Tuple[Dict[str, Any], Dict[str, Dict[str, int]], Dict[str, Any]]:
    from wechat_channel_live.account_policy_enforcement import (
        log_abnormal_account_alert,
        run_pre_cycle_session_releases,
    )
    from wechat_channel_live.behavior_a import BehaviorAEngine
    from wechat_channel_live.config import parse_demand_score_config
    from wechat_channel_live.demand_scoring import compute_demand_score, demand_score_breakdown, log_demand_score_breakdown
    from wechat_channel_live.scheduling_config import (
        build_account_policy_config,
        build_behavior_a_config,
        build_scheduler_executor_config,
        build_scheduler_loop_config,
    )
    from wechat_channel_live.scheduling_engine import run_scheduling_cycle

    policy = build_account_policy_config(cfg)
    executor_cfg = build_scheduler_executor_config(cfg)
    pre_releases = run_pre_cycle_session_releases(
        pool,
        policy,
        room_demand_scores=prev_room_scores,
        demand_score_recycle_delta=executor_cfg.demand_score_recycle_delta,
    )

    source = resolve_metrics_source(cfg)
    live_records: List[Any] = []
    active_counts = pool.count_active_accounts_per_room()
    if source == "auto_live":
        inputs, new_cumulative, live_records = discover_and_build_scheduling_inputs(
            cfg,
            active_counts=active_counts,
            prev_cumulative_by_live=prev_cumulative_by_live,
            interval_sec=interval_sec,
        )
    else:
        inputs = build_scheduling_inputs(cfg)
        new_cumulative = prev_cumulative_by_live

    demand_cfg = parse_demand_score_config(cfg.demand_score or None)
    strategy_cfg = _load_strategy_config(cfg)
    loop_cfg = build_scheduler_loop_config(cfg, interval_sec=interval_sec)
    behavior_cfg = build_behavior_a_config(cfg)

    room_scores: Dict[str, float] = {}
    room_metrics_detail: Dict[str, Dict[str, float]] = {}
    for inp in inputs:
        breakdown = demand_score_breakdown(inp.metrics, demand_cfg)
        room_scores[inp.room.id] = breakdown["demand_score"]
        room_metrics_detail[inp.room.id] = breakdown
        log_demand_score_breakdown(
            live_id=inp.room.id,
            room_name=inp.room.name,
            breakdown=breakdown,
            cfg=demand_cfg,
        )

    cycle = run_scheduling_cycle(
        inputs,
        pool,
        demand_cfg=demand_cfg,
        loop_cfg=loop_cfg,
        strategy_cfg=strategy_cfg,
        resolve_device=lambda aid: device_for_account(cfg, aid),
    )

    log_abnormal_account_alert(
        cycle.abnormal_account_ratio,
        loop_cfg.abnormal_account_ratio_alert_threshold,
        triggered=cycle.abnormal_ratio_alert,
    )

    core = {
        "metrics_source": source,
        "room_demand_scores": {k: round(v, 4) for k, v in room_scores.items()},
        "room_metrics_detail": room_metrics_detail,
        "scheduling": {
            "success": cycle.success,
            "failure_reason": cycle.failure_reason,
            "abnormal_account_ratio": round(cycle.abnormal_account_ratio, 4),
            "abnormal_ratio_alert": cycle.abnormal_ratio_alert,
            "assignments": [
                {
                    "account_id": a.account.id,
                    "nickname": a.account.nickname,
                    "room_id": a.room.id,
                    "room_name": a.room.name,
                    "room_demand_score": round(a.room_demand_score, 4),
                    "participation_prob": round(a.participation_prob, 4),
                    "device_id": device_for_account(cfg, a.account.id),
                }
                for a in cycle.assignments
            ],
        },
        "pool": pool,
        "engine": BehaviorAEngine(
            behavior_cfg,
            participation_cfg=strategy_cfg,
            max_accounts_per_room=cfg.max_accounts_per_room,
        ),
        "max_accounts_per_room": cfg.max_accounts_per_room,
        "demand_cfg": demand_cfg,
        "strategy_cfg": strategy_cfg,
        "participation_cfg": strategy_cfg,
        "behavior_cfg": behavior_cfg,
        "account_policy": policy,
        "executor_cfg": executor_cfg,
        "pre_cycle_releases": pre_releases,
        "room_scores": room_scores,
        "cycle": cycle,
    }
    report = _format_cycle_report(core, live_records=live_records, cycle_index=cycle_index)
    return report, new_cumulative, core


def log_participation_gates_for_assignments(
    assignments: List[Any],
    *,
    cycle_index: Optional[int] = None,
) -> List[dict]:
    """对调度分配结果做 P 掷骰并输出日志（dry-run 用，不启动 RPA）。"""
    from wechat_channel_live.triggers import log_rpa_participation_gate_summary, roll_rpa_execution

    if not assignments:
        return []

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

    log_rpa_participation_gate_summary(gates, cycle_index=cycle_index)
    return gates


def run_scheduler_loop(
    cfg: SchedulingConfig,
    *,
    interval_sec: float = 300.0,
    max_cycles: Optional[int] = None,
    report_dir: Optional[Path] = None,
    on_cycle_complete: Optional[Any] = None,
) -> None:
    pool = build_account_pool(cfg)
    prev_cumulative: Dict[str, Dict[str, int]] = {}
    prev_room_scores: Dict[str, float] = {}
    cycle_index = 0

    if report_dir:
        report_dir.mkdir(parents=True, exist_ok=True)

    logger.info("启动 auto_live 调度循环，间隔 %.0fs（Ctrl+C 退出）", interval_sec)

    try:
        while True:
            cycle_index += 1
            try:
                report, prev_cumulative, core = run_auto_live_scheduler_cycle(
                    cfg,
                    pool=pool,
                    prev_cumulative_by_live=prev_cumulative,
                    cycle_index=cycle_index,
                    interval_sec=interval_sec,
                    prev_room_scores=prev_room_scores,
                )
                prev_room_scores = dict(core.get("room_scores") or {})
                log_cycle_summary(report)
                if on_cycle_complete is None and core.get("cycle") is not None:
                    cycle = core["cycle"]
                    gates = log_participation_gates_for_assignments(
                        cycle.assignments,
                        cycle_index=cycle_index,
                    )
                    report["participation_gates"] = gates
                if report_dir:
                    path = report_dir / f"scheduler_cycle_{cycle_index:04d}.json"
                    path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
                if on_cycle_complete is not None:
                    on_cycle_complete(cfg, report, core, cycle_index)
            except Exception:
                logger.exception("调度周期 #%d 失败", cycle_index)

            if max_cycles is not None and cycle_index >= max_cycles:
                break
            time.sleep(interval_sec)
    except KeyboardInterrupt:
        logger.info("调度循环已停止")


def run_scheduling_core(cfg: SchedulingConfig) -> Dict[str, Any]:
    from wechat_channel_live.account_policy_enforcement import (
        log_abnormal_account_alert,
        run_pre_cycle_session_releases,
    )
    from wechat_channel_live.behavior_a import BehaviorAEngine
    from wechat_channel_live.config import parse_demand_score_config
    from wechat_channel_live.demand_scoring import compute_demand_score
    from wechat_channel_live.scheduling_config import (
        build_account_policy_config,
        build_behavior_a_config,
        build_scheduler_executor_config,
        build_scheduler_loop_config,
    )
    from wechat_channel_live.scheduling_engine import run_scheduling_cycle

    policy = build_account_policy_config(cfg)
    executor_cfg = build_scheduler_executor_config(cfg)
    pool = build_account_pool(cfg)
    pre_releases = run_pre_cycle_session_releases(
        pool,
        policy,
        demand_score_recycle_delta=executor_cfg.demand_score_recycle_delta,
    )
    inputs = build_scheduling_inputs(cfg)
    demand_cfg = parse_demand_score_config(cfg.demand_score or None)
    strategy_cfg = _load_strategy_config(cfg)
    loop_cfg = build_scheduler_loop_config(cfg)
    behavior_cfg = build_behavior_a_config(cfg)

    room_scores = {inp.room.id: compute_demand_score(inp.metrics, demand_cfg) for inp in inputs}
    cycle = run_scheduling_cycle(
        inputs,
        pool,
        demand_cfg=demand_cfg,
        loop_cfg=loop_cfg,
        strategy_cfg=strategy_cfg,
        resolve_device=lambda aid: device_for_account(cfg, aid),
    )

    log_abnormal_account_alert(
        cycle.abnormal_account_ratio,
        loop_cfg.abnormal_account_ratio_alert_threshold,
        triggered=cycle.abnormal_ratio_alert,
    )

    return {
        "metrics_source": resolve_metrics_source(cfg),
        "room_demand_scores": {k: round(v, 4) for k, v in room_scores.items()},
        "scheduling": {
            "success": cycle.success,
            "failure_reason": cycle.failure_reason,
            "abnormal_account_ratio": round(cycle.abnormal_account_ratio, 4),
            "abnormal_ratio_alert": cycle.abnormal_ratio_alert,
            "assignments": [
                {
                    "account_id": a.account.id,
                    "nickname": a.account.nickname,
                    "room_id": a.room.id,
                    "room_name": a.room.name,
                    "room_demand_score": round(a.room_demand_score, 4),
                    "participation_prob": round(a.participation_prob, 4),
                    "device_id": device_for_account(cfg, a.account.id),
                }
                for a in cycle.assignments
            ],
        },
        "pool": pool,
        "engine": BehaviorAEngine(
            behavior_cfg,
            participation_cfg=strategy_cfg,
            max_accounts_per_room=cfg.max_accounts_per_room,
        ),
        "max_accounts_per_room": cfg.max_accounts_per_room,
        "demand_cfg": demand_cfg,
        "strategy_cfg": strategy_cfg,
        "participation_cfg": strategy_cfg,
        "behavior_cfg": behavior_cfg,
        "account_policy": policy,
        "executor_cfg": executor_cfg,
        "pre_cycle_releases": pre_releases,
        "room_scores": room_scores,
        "cycle": cycle,
    }


def run_logic_only(cfg: SchedulingConfig) -> dict:
    from wechat_channel_live.account_policy_enforcement import (
        mark_account_enter_room,
        record_successful_message,
    )
    from wechat_channel_live.behavior_a import BehaviorAActionKind, sample_speak_interval_sec
    from wechat_channel_live.models import BehaviorAContext, LiveRoomRuntimeSnapshot
    from wechat_channel_live.triggers import log_rpa_participation_gate_summary, roll_rpa_execution

    core = run_scheduling_core(cfg)
    pool = core["pool"]
    engine = core["engine"]
    behavior_cfg = core["behavior_cfg"]
    policy = core["account_policy"]
    cycle = core["cycle"]

    plans_out: List[dict] = []
    participation_gates: List[dict] = []
    policy_events: List[dict] = []
    for assignment in cycle.assignments:
        gate_result = roll_rpa_execution(
            account_id=assignment.account.id,
            room_id=assignment.room.id,
            participation_prob=float(assignment.participation_prob),
            nickname=getattr(assignment.account, "nickname", "") or assignment.account.id,
            room_name=getattr(assignment.room, "name", "") or assignment.room.id,
        )
        participation_gates.append(gate_result.to_dict())
        if not gate_result.execute_rpa:
            continue

        score = float(core["room_scores"].get(assignment.room.id, assignment.room_demand_score))
        snap = pool.get_runtime_snapshot(assignment.account.id)
        if snap is None:
            continue
        if snap.active_room_id != assignment.room.id:
            mark_account_enter_room(pool, assignment.account.id, assignment.room.id, demand_score=score)
        snap = pool.get_runtime_snapshot(assignment.account.id) or snap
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
        release = None
        if plan.action == BehaviorAActionKind.TEXT_COMMENT and plan.text:
            engine.confirm_text_used(ctx.room.room_id, plan.text)
            release = record_successful_message(pool, assignment.account.id, policy)
        plans_out.append(
            {
                "account_id": assignment.account.id,
                "room_id": assignment.room.id,
                "participation_prob": round(gate_result.participation_prob, 4),
                "roll": round(gate_result.roll, 4),
                "execute_rpa": True,
                "action": plan.action.value,
                "text": plan.text,
                "reason": plan.reason_trace,
                "delay": plan.delay_before_execute_sec,
                "policy_release": release,
            }
        )
        if release:
            policy_events.append(release)

    log_rpa_participation_gate_summary(participation_gates)
    logger.info(
        "[调度决策] 下次发言间隔采样: %.1fs",
        round(sample_speak_interval_sec(behavior_cfg), 1),
    )
    return {
        "dry_run": True,
        "scheduling": core["scheduling"],
        "room_demand_scores": core["room_demand_scores"],
        "participation_gates": participation_gates,
        "pre_cycle_releases": core.get("pre_cycle_releases") or [],
        "policy_events": policy_events,
        "plans": plans_out,
    }
