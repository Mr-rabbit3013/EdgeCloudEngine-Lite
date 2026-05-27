# -*- coding: utf-8 -*-
"""行为 A/B/C 计划解析：优先 C → B → A。"""

from __future__ import annotations

from typing import Any, Dict, Tuple

from wechat_channel_live.behavior_a import BehaviorAActionKind, BehaviorAEngine, BehaviorAPlan
from wechat_channel_live.behavior_b import BehaviorBEngine
from wechat_channel_live.behavior_b_topic import BehaviorBTopicStore
from wechat_channel_live.behavior_c import BehaviorCEngine
from wechat_channel_live.behavior_c_comment import BehaviorCCommentStore
from wechat_channel_live.config import BehaviorBConfig, BehaviorCConfig
from wechat_channel_live.models import BehaviorAContext
from wechat_channel_live.scheduling_config import SchedulingConfig


def water_account_ids_from_config(cfg: SchedulingConfig) -> list[str]:
    return [a.account_id for a in cfg.accounts if a.account_id]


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
) -> Tuple[BehaviorAPlan, str, Any]:
    """
    返回 ``(plan, behavior_kind, active_engine)``。

    behavior_kind 为 ``behavior_c`` / ``behavior_b`` / ``behavior_a``。
    """
    participation_prob = assignment.get("participation_prob")
    continuation = bool(assignment.get("continuation"))
    room_id = ctx.room.room_id
    water_ids = water_account_ids_from_config(cfg)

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
            return c_plan, "behavior_c", c_engine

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
            return b_plan, "behavior_b", b_engine

    a_plan = a_engine.maybe_plan(
        ctx,
        higher_priority_pending=False,
        skip_participation_roll=True,
        participation_prob=participation_prob,
        continuation=continuation,
    )
    return a_plan, "behavior_a", a_engine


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
