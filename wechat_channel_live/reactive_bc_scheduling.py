# -*- coding: utf-8 -*-
"""行为 B/C 被动响应：在场账号在 Redis 有触发事件时补发续发分配。"""

from __future__ import annotations

import logging
import time
from typing import Callable, Dict, List, Optional

from wechat_channel_live.account_pool import AccountPool, AccountPoolEntry
from wechat_channel_live.behavior_b_topic import BehaviorBTopicStore
from wechat_channel_live.behavior_c_comment import BehaviorCCommentStore
from wechat_channel_live.behavior_planning import behavior_kind_label, water_account_ids_from_config
from wechat_channel_live.config import (
    AccountPolicyConfig,
    BehaviorBConfig,
    BehaviorCConfig,
    SchedulingStrategyConfig,
)
from wechat_channel_live.models import (
    Account,
    BehaviorAContext,
    LiveRoomRuntimeSnapshot,
    SchedulerAssignment,
)
from wechat_channel_live.participation_probability import participation_probability_from_demand
from wechat_channel_live.scheduling_config import SchedulingConfig
from wechat_channel_live.scheduling_engine import LiveRoomSchedulingInput, SchedulingCycleResult
from wechat_channel_live.triggers import preconditions_reactive_b

logger = logging.getLogger(__name__)


def _iter_in_room_candidates(
    pool: AccountPool,
    room_ids: List[str],
) -> List[AccountPoolEntry]:
    """已在目标直播间、未计划退场的账号（不要求调度层 min_gap，由 B/C 前置再筛）。"""
    pool.refresh_expired_cooldowns()
    now = time.time()
    want = {rid for rid in room_ids if rid}
    out: List[AccountPoolEntry] = []
    for entry in pool.entries:
        snap = entry.snapshot
        rid = snap.active_room_id
        if not rid or rid not in want:
            continue
        if snap.pending_exit_at is not None:
            continue
        if not pool._passes_base_assign_checks(snap, now):
            continue
        if snap.messages_this_session >= snap.session_message_cap:
            continue
        out.append(entry)
    return out


def _resolve_reactive_behavior(
    *,
    room_id: str,
    account_id: str,
    ctx: BehaviorAContext,
    cfg: SchedulingConfig,
    b_cfg: BehaviorBConfig,
    c_cfg: BehaviorCConfig,
    topic_store: BehaviorBTopicStore,
    comment_store: BehaviorCCommentStore,
) -> Optional[str]:
    """若 Redis 有就绪的 B/C 触发且账号满足 reactive 前置，返回 behavior_kind。"""
    water_ids = water_account_ids_from_config(cfg)
    auto_live_raw = cfg.auto_live or {}

    if c_cfg.enabled:
        comment = comment_store.evaluate(
            room_id,
            cfg=c_cfg,
            auto_live_raw=auto_live_raw,
            water_account_ids=water_ids,
        )
        if (
            comment.ready
            and comment.trigger_key
            and not comment_store.account_already_responded(
                room_id, account_id, comment.trigger_key
            )
            and preconditions_reactive_b(ctx, c_cfg).ok
        ):
            return "behavior_c"

    if b_cfg.enabled:
        topic = topic_store.evaluate(
            room_id,
            cfg=b_cfg,
            auto_live_raw=auto_live_raw,
            water_account_ids=water_ids,
        )
        if (
            topic.ready
            and topic.trigger_key
            and not topic_store.account_already_responded(
                room_id, account_id, topic.trigger_key
            )
            and preconditions_reactive_b(ctx, b_cfg).ok
        ):
            return "behavior_b"

    return None


def append_reactive_bc_assignments(
    cycle: SchedulingCycleResult,
    pool: AccountPool,
    rooms: List[LiveRoomSchedulingInput],
    room_scores: Dict[str, float],
    *,
    cfg: SchedulingConfig,
    topic_store: BehaviorBTopicStore,
    comment_store: BehaviorCCommentStore,
    b_cfg: BehaviorBConfig,
    c_cfg: BehaviorCConfig,
    strategy_cfg: SchedulingStrategyConfig,
    account_policy: AccountPolicyConfig,
    resolve_device: Optional[Callable[[str], Optional[str]]] = None,
    max_accounts_per_room: int = 2,
) -> int:
    """
    为「已在直播间 + Redis 有 B/C 就绪事件 + 满足 B/C 发言间隔」的账号补续发分配。

    在常规 Step3 无分配或仅有新进房分配时追加 ``continuation=True``，专供被动响应。
    """
    _ = account_policy
    if not rooms or (not b_cfg.enabled and not c_cfg.enabled):
        return 0

    room_by_id = {r.room.id: r for r in rooms}
    assigned_ids = {a.account.id for a in cycle.assignments}
    added = 0

    for entry in _iter_in_room_candidates(pool, list(room_by_id.keys())):
        snap = entry.snapshot
        account_id = snap.account_id
        room_id = snap.active_room_id or ""
        if account_id in assigned_ids or room_id not in room_by_id:
            continue

        room_input = room_by_id[room_id]
        score = float(room_scores.get(room_id, 0.0))
        prob = participation_probability_from_demand(
            score,
            strategy_cfg,
            max_accounts_per_room=max_accounts_per_room,
        )

        ctx = BehaviorAContext(
            room=LiveRoomRuntimeSnapshot(
                room_id=room_id,
                demand_score=score,
                danmu_density_metric=0.0,
                like_rate_5m=0.0,
            ),
            account=snap,
        )
        behavior_kind = _resolve_reactive_behavior(
            room_id=room_id,
            account_id=account_id,
            ctx=ctx,
            cfg=cfg,
            b_cfg=b_cfg,
            c_cfg=c_cfg,
            topic_store=topic_store,
            comment_store=comment_store,
        )
        if behavior_kind is None:
            continue

        nick = snap.display_nickname or account_id
        device_label = resolve_device(account_id) if resolve_device else None
        cycle.assignments.append(
            SchedulerAssignment(
                account=Account(id=account_id, nickname=nick),
                room=room_input.room,
                room_demand_score=score,
                participation_prob=prob,
                continuation=True,
            )
        )
        assigned_ids.add(account_id)
        added += 1
        logger.info(
            "[调度决策][Step3] %s reactive 续发 account=%s → room=%s device=%s P=%.2f "
            "（真机行为 A/B/C 见 [RPA][本轮行为]）",
            behavior_kind_label(behavior_kind),
            account_id,
            room_id,
            device_label or "-",
            prob,
        )

    if added:
        cycle.success = True
        logger.info(
            "[调度决策][Step3] 行为 B/C reactive 追加 %d 条续发分配（合计 assignments=%d）",
            added,
            len(cycle.assignments),
        )
    return added
