# -*- coding: utf-8 -*-
"""行为 A/B/C 计划：A 先执行，完成后 B/C 在直播间内各自按共用 P 独立掷骰。"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from wechat_channel_live.behavior_a import BehaviorAActionKind, BehaviorAEngine, BehaviorAPlan
from wechat_channel_live.behavior_b import BehaviorBEngine, resolve_effective_participation_prob
from wechat_channel_live.behavior_b_topic import BehaviorBTopicStore
from wechat_channel_live.behavior_c import BehaviorCEngine
from wechat_channel_live.behavior_c_comment import BehaviorCCommentStore
from wechat_channel_live.config import BehaviorBConfig, BehaviorCConfig
from wechat_channel_live.models import BehaviorAContext
from wechat_channel_live.scheduling_config import SchedulingConfig
from wechat_channel_live.triggers import roll_behavior_participation

logger = logging.getLogger(__name__)

BEHAVIOR_KIND_LABELS: Dict[str, str] = {
    "behavior_a": "行为A",
    "behavior_b": "行为B",
    "behavior_c": "行为C",
}


def behavior_kind_label(behavior_kind: str) -> str:
    return BEHAVIOR_KIND_LABELS.get(behavior_kind, behavior_kind)


@dataclass
class BehaviorPhaseResult:
    """单行为阶段：计划 + 独立 P 掷骰结果。"""

    behavior_kind: str
    plan: BehaviorAPlan
    engine: Any
    participation_prob: float = 0.0
    p_roll: float = 0.0
    p_hit: bool = False
    executed: bool = False
    ok: bool = False
    extra: Dict[str, Any] = field(default_factory=dict)


@dataclass
class AbcBehaviorSequence:
    """一条 assignment 上 A→B→C 三阶段计划（均在进房之后）。"""

    phases: List[BehaviorPhaseResult] = field(default_factory=list)

    def phase(self, behavior_kind: str) -> Optional[BehaviorPhaseResult]:
        for p in self.phases:
            if p.behavior_kind == behavior_kind:
                return p
        return None


def log_rpa_behavior_decision(
    *,
    account_id: str,
    room_id: str,
    room_name: str = "",
    behavior_kind: str,
    plan: BehaviorAPlan,
    continuation: bool = False,
    execute_plan: Optional[bool] = None,
    device_id: str = "",
    p_hit: Optional[bool] = None,
    p_roll: Optional[float] = None,
    participation_prob: Optional[float] = None,
    phase_order: str = "",
) -> None:
    """本轮 RPA 单行为阶段日志（便于 grep ``[本轮行为]``）。"""
    label = behavior_kind_label(behavior_kind)
    room_disp = (room_name or room_id).strip() or room_id
    exec_hint = ""
    if execute_plan is False:
        exec_hint = " 仅计划未真机"
    elif execute_plan is True:
        exec_hint = " 将真机执行" if plan.action != BehaviorAActionKind.NONE else " 无动作"
    cont = "续发" if continuation else "新进房"
    p_part = ""
    if p_hit is not None:
        p_part = f" P命中={p_hit}"
        if p_roll is not None and participation_prob is not None:
            p_part += f" roll={p_roll:.4f} P={participation_prob:.2f}"
    order_part = f" 顺序={phase_order}" if phase_order else ""
    logger.info(
        "[调度决策][RPA][本轮行为] device=%s 账号=%s 直播间=%s(%s) → %s "
        "action=%s continuation=%s 原因=%s text=%r%s%s%s",
        device_id or "-",
        account_id,
        room_disp,
        room_id,
        label,
        plan.action.value,
        cont,
        plan.reason_trace or "-",
        plan.text,
        exec_hint,
        p_part,
        order_part,
    )


def summarize_device_behavior_reports(device_report: Dict[str, Any]) -> Dict[str, int]:
    counts = {"behavior_a": 0, "behavior_b": 0, "behavior_c": 0, "none": 0}
    for key in ("behavior_a", "behavior_b", "behavior_c"):
        for entry in device_report.get(key) or []:
            if not isinstance(entry, dict):
                continue
            action = str(entry.get("action") or "")
            if action in ("", "none"):
                counts["none"] += 1
            else:
                counts[key] += 1
    return counts


def log_device_behavior_summary(device_id: str, device_report: Dict[str, Any]) -> None:
    counts = summarize_device_behavior_reports(device_report)
    logger.info(
        "[调度决策][RPA][本轮行为][设备汇总] device=%s "
        "行为A=%d 行为B=%d 行为C=%d 无动作=%d",
        device_id,
        counts["behavior_a"],
        counts["behavior_b"],
        counts["behavior_c"],
        counts["none"],
    )


def log_cycle_behavior_summary(device_reports: List[Dict[str, Any]]) -> None:
    total = {"behavior_a": 0, "behavior_b": 0, "behavior_c": 0, "none": 0}
    for report in device_reports:
        c = summarize_device_behavior_reports(report)
        for k in total:
            total[k] += c[k]
    logger.info(
        "[调度决策][RPA][本轮行为][周期汇总] 设备数=%d "
        "行为A=%d 行为B=%d 行为C=%d 无动作=%d",
        len(device_reports),
        total["behavior_a"],
        total["behavior_b"],
        total["behavior_c"],
        total["none"],
    )


def water_account_ids_from_config(cfg: SchedulingConfig) -> list[str]:
    return [a.account_id for a in cfg.accounts if a.account_id]


def _phase_from_plan(
    behavior_kind: str,
    plan: BehaviorAPlan,
    engine: Any,
    *,
    p_hit: bool,
    p_roll: float,
    participation_prob: float,
) -> BehaviorPhaseResult:
    return BehaviorPhaseResult(
        behavior_kind=behavior_kind,
        plan=plan,
        engine=engine,
        participation_prob=participation_prob,
        p_roll=p_roll,
        p_hit=p_hit,
    )


def _assignment_p_context(
    assignment: Dict[str, Any],
    ctx: BehaviorAContext,
    *,
    account_id: str = "",
    nickname: str = "",
    room_name: str = "",
) -> tuple[float, bool, str, str, str]:
    participation_prob = float(assignment.get("participation_prob") or 0.0)
    continuation = bool(assignment.get("continuation"))
    room_id = ctx.room.room_id
    nick = nickname or ctx.account.account_id
    rname = room_name or room_id
    return participation_prob, continuation, room_id, nick, rname


def plan_behavior_a_phase(
    *,
    ctx: BehaviorAContext,
    assignment: Dict[str, Any],
    a_engine: BehaviorAEngine,
    account_id: str = "",
    nickname: str = "",
    room_name: str = "",
) -> BehaviorPhaseResult:
    """进房后第一阶段：行为 A，独立掷 P。"""
    p, continuation, room_id, nick, rname = _assignment_p_context(
        assignment, ctx, account_id=account_id, nickname=nickname, room_name=room_name
    )
    p_hit, roll, p_used = roll_behavior_participation(
        "A",
        account_id=account_id or ctx.account.account_id,
        room_id=room_id,
        participation_prob=p,
        nickname=nick,
        room_name=rname,
    )
    if p_hit:
        plan = a_engine.maybe_plan(
            ctx,
            higher_priority_pending=False,
            skip_participation_roll=True,
            participation_prob=p,
            continuation=continuation,
        )
    else:
        plan = BehaviorAPlan(BehaviorAActionKind.NONE, reason_trace="participation_roll_miss_a")
    return _phase_from_plan("behavior_a", plan, a_engine, p_hit=p_hit, p_roll=roll, participation_prob=p_used)


def plan_behavior_b_phase(
    *,
    ctx: BehaviorAContext,
    assignment: Dict[str, Any],
    b_engine: BehaviorBEngine,
    b_cfg: BehaviorBConfig,
    topic_store: BehaviorBTopicStore,
    cfg: SchedulingConfig,
    ignore_min_gap: bool = True,
    account_id: str = "",
    nickname: str = "",
    room_name: str = "",
) -> BehaviorPhaseResult:
    """行为 A 完成后：行为 B（须在直播间），独立掷 P。"""
    p, _, room_id, nick, rname = _assignment_p_context(
        assignment, ctx, account_id=account_id, nickname=nickname, room_name=room_name
    )
    water_ids = water_account_ids_from_config(cfg)
    topic = topic_store.evaluate(
        room_id,
        cfg=b_cfg,
        auto_live_raw=cfg.auto_live or {},
        water_account_ids=water_ids,
    )
    b_already = False
    if topic.trigger_key:
        b_already = topic_store.account_already_responded(
            room_id, ctx.account.account_id, topic.trigger_key
        )
    eff_p = resolve_effective_participation_prob(
        ctx.room.demand_score,
        topic.has_natural_reply,
        cfg=b_cfg,
        participation_cfg=b_engine.participation_cfg,
        participation_prob=p,
        max_accounts_per_room=b_engine.max_accounts_per_room,
    )
    p_hit, roll, p_used = roll_behavior_participation(
        "B",
        account_id=account_id or ctx.account.account_id,
        room_id=room_id,
        participation_prob=p,
        nickname=nick,
        room_name=rname,
        effective_prob=eff_p,
    )
    if p_hit:
        plan = b_engine.maybe_plan(
            ctx,
            topic=topic,
            skip_participation_roll=True,
            participation_prob=p,
            account_already_responded=b_already,
            ignore_min_gap=ignore_min_gap,
        )
    else:
        plan = BehaviorAPlan(BehaviorAActionKind.NONE, reason_trace="participation_roll_miss_b")
    return _phase_from_plan("behavior_b", plan, b_engine, p_hit=p_hit, p_roll=roll, participation_prob=p_used)


def plan_behavior_c_phase(
    *,
    ctx: BehaviorAContext,
    assignment: Dict[str, Any],
    c_engine: BehaviorCEngine,
    c_cfg: BehaviorCConfig,
    comment_store: BehaviorCCommentStore,
    cfg: SchedulingConfig,
    ignore_min_gap: bool = True,
    account_id: str = "",
    nickname: str = "",
    room_name: str = "",
) -> BehaviorPhaseResult:
    """行为 A 完成后：行为 C（须在直播间），独立掷 P。"""
    p, _, room_id, nick, rname = _assignment_p_context(
        assignment, ctx, account_id=account_id, nickname=nickname, room_name=room_name
    )
    water_ids = water_account_ids_from_config(cfg)
    natural = comment_store.evaluate(
        room_id,
        cfg=c_cfg,
        auto_live_raw=cfg.auto_live or {},
        water_account_ids=water_ids,
    )
    c_already = False
    if natural.trigger_key:
        c_already = comment_store.account_already_responded(
            room_id, ctx.account.account_id, natural.trigger_key
        )
    p_hit, roll, p_used = roll_behavior_participation(
        "C",
        account_id=account_id or ctx.account.account_id,
        room_id=room_id,
        participation_prob=p,
        nickname=nick,
        room_name=rname,
    )
    if p_hit:
        plan = c_engine.maybe_plan(
            ctx,
            comment=natural,
            skip_participation_roll=True,
            participation_prob=p,
            account_already_responded=c_already,
            ignore_min_gap=ignore_min_gap,
        )
    else:
        plan = BehaviorAPlan(BehaviorAActionKind.NONE, reason_trace="participation_roll_miss_c")
    return _phase_from_plan("behavior_c", plan, c_engine, p_hit=p_hit, p_roll=roll, participation_prob=p_used)


def plan_behavior_abc_sequence(
    *,
    ctx: BehaviorAContext,
    assignment: Dict[str, Any],
    a_engine: BehaviorAEngine,
    b_engine: BehaviorBEngine,
    c_engine: BehaviorCEngine,
    b_cfg: BehaviorBConfig,
    c_cfg: BehaviorCConfig,
    topic_store: BehaviorBTopicStore,
    comment_store: BehaviorCCommentStore,
    cfg: SchedulingConfig,
    after_a_ignore_min_gap_for_bc: bool = True,
    account_id: str = "",
    nickname: str = "",
    room_name: str = "",
) -> AbcBehaviorSequence:
    """一次性规划三阶段（dry-run）；真机 RPA 请分阶段调用 plan_behavior_*_phase。"""
    phases = [
        plan_behavior_a_phase(
            ctx=ctx,
            assignment=assignment,
            a_engine=a_engine,
            account_id=account_id,
            nickname=nickname,
            room_name=room_name,
        ),
        plan_behavior_b_phase(
            ctx=ctx,
            assignment=assignment,
            b_engine=b_engine,
            b_cfg=b_cfg,
            topic_store=topic_store,
            cfg=cfg,
            ignore_min_gap=after_a_ignore_min_gap_for_bc,
            account_id=account_id,
            nickname=nickname,
            room_name=room_name,
        ),
        plan_behavior_c_phase(
            ctx=ctx,
            assignment=assignment,
            c_engine=c_engine,
            c_cfg=c_cfg,
            comment_store=comment_store,
            cfg=cfg,
            ignore_min_gap=after_a_ignore_min_gap_for_bc,
            account_id=account_id,
            nickname=nickname,
            room_name=room_name,
        ),
    ]
    return AbcBehaviorSequence(phases=phases)


# 兼容旧互斥解析（dry-run 工具若仍引用可保留）
@dataclass(frozen=True)
class AbcBehaviorResolution:
    plan: BehaviorAPlan
    behavior_kind: str
    engine: Any
    skipped_c_reason: str = ""
    skipped_b_reason: str = ""


def resolve_abc_behavior_plan(
    *,
    ctx: BehaviorAContext,
    assignment: Dict[str, Any],
    a_engine: BehaviorAEngine,
    b_engine: BehaviorBEngine,
    c_engine: BehaviorCEngine,
    b_cfg: BehaviorBConfig,
    c_cfg: BehaviorCConfig,
    topic_store: BehaviorBTopicStore,
    comment_store: BehaviorCCommentStore,
    cfg: SchedulingConfig,
) -> AbcBehaviorResolution:
    """已弃用：请使用 ``plan_behavior_abc_sequence``（A→B→C 各自掷 P）。"""
    seq = plan_behavior_abc_sequence(
        ctx=ctx,
        assignment=assignment,
        a_engine=a_engine,
        b_engine=b_engine,
        c_engine=c_engine,
        b_cfg=b_cfg,
        c_cfg=c_cfg,
        topic_store=topic_store,
        comment_store=comment_store,
        cfg=cfg,
        after_a_ignore_min_gap_for_bc=False,
    )
    for kind in ("behavior_c", "behavior_b", "behavior_a"):
        ph = seq.phase(kind)
        if ph and ph.plan.action != BehaviorAActionKind.NONE:
            return AbcBehaviorResolution(ph.plan, kind, ph.engine)
    ph_a = seq.phase("behavior_a") or seq.phases[0]
    return AbcBehaviorResolution(
        ph_a.plan,
        "behavior_a",
        ph_a.engine,
        skipped_c_reason=seq.phase("behavior_c").plan.reason_trace if seq.phase("behavior_c") else "",
        skipped_b_reason=seq.phase("behavior_b").plan.reason_trace if seq.phase("behavior_b") else "",
    )


resolve_ab_behavior_plan = resolve_abc_behavior_plan


def mark_behavior_b_topic_responded(
    *,
    topic_store: BehaviorBTopicStore,
    cfg: SchedulingConfig,
    b_cfg: BehaviorBConfig,
    room_id: str,
    account_id: str,
) -> None:
    topic = topic_store.evaluate(
        room_id,
        cfg=b_cfg,
        auto_live_raw=cfg.auto_live or {},
        water_account_ids=water_account_ids_from_config(cfg),
    )
    if topic.trigger_key:
        topic_store.mark_account_responded(room_id, account_id, topic.trigger_key)


def mark_behavior_c_comment_responded(
    *,
    comment_store: BehaviorCCommentStore,
    cfg: SchedulingConfig,
    c_cfg: BehaviorCConfig,
    room_id: str,
    account_id: str,
) -> None:
    comment = comment_store.evaluate(
        room_id,
        cfg=c_cfg,
        auto_live_raw=cfg.auto_live or {},
        water_account_ids=water_account_ids_from_config(cfg),
    )
    if comment.trigger_key:
        comment_store.mark_account_responded(room_id, account_id, comment.trigger_key)
