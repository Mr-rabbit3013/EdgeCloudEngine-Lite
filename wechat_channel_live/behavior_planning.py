# -*- coding: utf-8 -*-
"""行为 A/B/C 计划解析：优先 C → B → A。"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any, Dict, List, Optional

from wechat_channel_live.behavior_a import BehaviorAActionKind, BehaviorAEngine, BehaviorAPlan
from wechat_channel_live.behavior_b import BehaviorBEngine
from wechat_channel_live.behavior_b_topic import BehaviorBTopicStore
from wechat_channel_live.behavior_c import BehaviorCEngine
from wechat_channel_live.behavior_c_comment import BehaviorCCommentStore
from wechat_channel_live.config import BehaviorBConfig, BehaviorCConfig
from wechat_channel_live.models import BehaviorAContext
from wechat_channel_live.scheduling_config import SchedulingConfig

logger = logging.getLogger(__name__)

# behavior_kind → 日志展示名
BEHAVIOR_KIND_LABELS: Dict[str, str] = {
    "behavior_a": "行为A",
    "behavior_b": "行为B",
    "behavior_c": "行为C",
}


def behavior_kind_label(behavior_kind: str) -> str:
    """返回 ``行为A`` / ``行为B`` / ``行为C`` 等中文标签。"""
    return BEHAVIOR_KIND_LABELS.get(behavior_kind, behavior_kind)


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
    skipped_c_reason: str = "",
    skipped_b_reason: str = "",
) -> None:
    """
    本轮 RPA 行为判定结果（统一格式，便于 grep ``[本轮行为]``）。

    ``skipped_*_reason`` 为 C/B 未命中时的 ``reason_trace``（命中时留空）。
    """
    label = behavior_kind_label(behavior_kind)
    room_disp = (room_name or room_id).strip() or room_id
    exec_hint = ""
    if execute_plan is False:
        exec_hint = " 仅计划未真机"
    elif execute_plan is True:
        exec_hint = " 将真机执行" if plan.action != BehaviorAActionKind.NONE else " 无动作"
    cont = "续发" if continuation else "新进房"
    skip_parts: List[str] = []
    if skipped_c_reason:
        skip_parts.append(f"C:{skipped_c_reason}")
    if skipped_b_reason:
        skip_parts.append(f"B:{skipped_b_reason}")
    skip_note = f" 未命中[{'; '.join(skip_parts)}]" if skip_parts else ""
    logger.info(
        "[调度决策][RPA][本轮行为] device=%s 账号=%s 直播间=%s(%s) → %s "
        "action=%s continuation=%s 原因=%s text=%r%s%s",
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
        skip_note,
    )


def summarize_device_behavior_reports(device_report: Dict[str, Any]) -> Dict[str, int]:
    """从设备 RPA 报告统计各行为条数（含计划未执行）。"""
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
    """单设备本轮 RPA 行为汇总。"""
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
    """整轮 RPA 跨设备行为汇总。"""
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


@dataclass(frozen=True)
class AbcBehaviorResolution:
    """C→B→A 行为判定结果（含未命中原因，供 RPA 日志）。"""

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
    """
    返回 ``AbcBehaviorResolution``。

    ``behavior_kind`` 为 ``behavior_c`` / ``behavior_b`` / ``behavior_a``。
    """
    participation_prob = assignment.get("participation_prob")
    continuation = bool(assignment.get("continuation"))
    room_id = ctx.room.room_id
    water_ids = water_account_ids_from_config(cfg)
    skipped_c_reason = ""
    skipped_b_reason = ""

    if c_cfg.enabled:
        natural = comment_store.evaluate(
            room_id,
            cfg=c_cfg,
            auto_live_raw=cfg.auto_live or {},
            water_account_ids=water_ids,
        )
        c_already = False
        if natural.trigger_key:
            c_already = comment_store.account_already_responded(
                room_id,
                ctx.account.account_id,
                natural.trigger_key,
            )
        c_plan = c_engine.maybe_plan(
            ctx,
            comment=natural,
            skip_participation_roll=True,
            participation_prob=participation_prob,
            account_already_responded=c_already,
        )
        if c_plan.action != BehaviorAActionKind.NONE:
            return AbcBehaviorResolution(c_plan, "behavior_c", c_engine)
        skipped_c_reason = c_plan.reason_trace or natural.reason or "behavior_c_not_applicable"
    else:
        skipped_c_reason = "behavior_c_disabled"

    if b_cfg.enabled:
        topic = topic_store.evaluate(
            room_id,
            cfg=b_cfg,
            auto_live_raw=cfg.auto_live or {},
            water_account_ids=water_ids,
        )
        b_already = False
        if topic.trigger_key:
            b_already = topic_store.account_already_responded(
                room_id,
                ctx.account.account_id,
                topic.trigger_key,
            )
        b_plan = b_engine.maybe_plan(
            ctx,
            topic=topic,
            skip_participation_roll=True,
            participation_prob=participation_prob,
            account_already_responded=b_already,
        )
        if b_plan.action != BehaviorAActionKind.NONE:
            return AbcBehaviorResolution(b_plan, "behavior_b", b_engine)
        skipped_b_reason = b_plan.reason_trace or topic.reason or "behavior_b_not_applicable"
    else:
        skipped_b_reason = "behavior_b_disabled"

    a_plan = a_engine.maybe_plan(
        ctx,
        higher_priority_pending=False,
        skip_participation_roll=True,
        participation_prob=participation_prob,
        continuation=continuation,
    )
    return AbcBehaviorResolution(
        a_plan,
        "behavior_a",
        a_engine,
        skipped_c_reason=skipped_c_reason,
        skipped_b_reason=skipped_b_reason,
    )


# 兼容旧名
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
