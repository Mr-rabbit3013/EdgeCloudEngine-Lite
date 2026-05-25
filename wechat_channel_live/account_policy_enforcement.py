# -*- coding: utf-8 -*-
"""账号策略 enforcement：调度周期前后的在场/发言/冷却判断。"""

from __future__ import annotations

import logging
import time
from typing import Any, Dict, List, Optional

from wechat_channel_live.account_pool import AccountPool
from wechat_channel_live.config import AccountPolicyConfig
from wechat_channel_live.models import AccountRuntimeSnapshot

logger = logging.getLogger(__name__)


def release_account_with_cooldown(
    pool: AccountPool,
    account_id: str,
    policy: AccountPolicyConfig,
    reason: str,
) -> dict:
    """账号退出直播间并进入冷却。"""
    snap = pool.get_runtime_snapshot(account_id)
    room_id = snap.active_room_id if snap else None
    pool.release_with_cooldown(
        account_id,
        policy.cooldown_after_exit_minutes,
        reason=reason,
    )
    logger.info(
        "[调度决策][账号策略] 账号=%s 退出直播间=%s 原因=%s 冷却=%dmin",
        account_id,
        room_id or "-",
        reason,
        policy.cooldown_after_exit_minutes,
    )
    return {
        "account_id": account_id,
        "room_id": room_id,
        "reason": reason,
        "cooldown_minutes": policy.cooldown_after_exit_minutes,
    }


def check_session_release_reason(
    snap: AccountRuntimeSnapshot,
    policy: AccountPolicyConfig,
    *,
    now: Optional[float] = None,
) -> Optional[str]:
    """判断在场账号是否应退场（时长或单场发言上限）。"""
    if not snap.active_room_id:
        return None
    now = now or time.time()
    if snap.session_entered_at is not None:
        duration_min = (now - snap.session_entered_at) / 60.0
        cap = snap.max_presence_minutes or policy.max_presence_minutes
        if duration_min >= cap:
            return f"在场时长超过上限 {cap}min（当前 {duration_min:.1f}min）"
    session_cap = snap.session_message_cap or policy.max_messages_per_session
    if snap.messages_this_session >= session_cap:
        return f"单场发言数达到上限 {session_cap} 条"
    return None


def run_pre_cycle_session_releases(
    pool: AccountPool,
    policy: AccountPolicyConfig,
    *,
    room_demand_scores: Optional[Dict[str, float]] = None,
    demand_score_recycle_delta: float = 15.0,
) -> List[dict]:
    """
    每轮调度开始前：对仍在场账号执行 Step5 类判断并释放。

    - 单次在场时长上限
    - 单场发言数上限
    - 直播间需求评分显著回落（可选）
    """
    releases: List[dict] = []
    now = time.time()
    for snap in list(pool.iter_snapshots()):
        if not snap.active_room_id:
            continue
        reason = check_session_release_reason(snap, policy, now=now)
        if reason is None and room_demand_scores is not None:
            latest = room_demand_scores.get(snap.active_room_id)
            entry_score = snap.session_demand_score_at_entry
            if latest is not None and entry_score > 0:
                if latest < entry_score - demand_score_recycle_delta:
                    reason = (
                        f"直播间需求评分回落: {latest:.1f} < {entry_score:.1f} - {demand_score_recycle_delta}"
                    )
        if reason:
            releases.append(release_account_with_cooldown(pool, snap.account_id, policy, reason))
    if releases:
        logger.info("[调度决策][账号策略] 调度前释放 %d 个在场账号", len(releases))
    return releases


def maybe_release_after_message(
    pool: AccountPool,
    account_id: str,
    policy: AccountPolicyConfig,
) -> Optional[dict]:
    """发言成功后检查是否触达单场上限或时长上限，必要时退场。"""
    snap = pool.get_runtime_snapshot(account_id)
    if snap is None:
        return None
    reason = check_session_release_reason(snap, policy)
    if not reason:
        return None
    return release_account_with_cooldown(pool, account_id, policy, reason)


def mark_account_enter_room(
    pool: AccountPool,
    account_id: str,
    room_id: str,
    *,
    demand_score: float = 0.0,
) -> None:
    """记录账号进场（含单场计数清零与进场时间）。"""
    pool.mark_enter_room(account_id, room_id, demand_score_at_entry=demand_score)
    logger.info(
        "[调度决策][账号策略] 账号=%s 进入直播间=%s demand_score=%.2f",
        account_id,
        room_id,
        demand_score,
    )


def record_successful_message(
    pool: AccountPool,
    account_id: str,
    policy: AccountPolicyConfig,
) -> Optional[dict]:
    """成功发言后更新计数，并在触达上限时退场。"""
    pool.record_message_sent(account_id)
    snap = pool.get_runtime_snapshot(account_id)
    if snap is None:
        return None
    logger.info(
        "[调度决策][账号策略] 账号=%s 发言计数 session=%d/%d daily=%d/%d",
        account_id,
        snap.messages_this_session,
        snap.session_message_cap,
        snap.messages_today,
        snap.daily_message_cap,
    )
    return maybe_release_after_message(pool, account_id, policy)


def apply_policy_events_to_pool(
    pool: AccountPool,
    policy: AccountPolicyConfig,
    events: List[dict],
) -> List[dict]:
    """将 RPA 子进程/设备报告中的账号策略事件合并回主进程账号池。"""
    applied: List[dict] = []
    for event in events:
        event_type = event.get("type")
        account_id = str(event.get("account_id") or "")
        if not account_id:
            continue
        if event_type == "enter":
            mark_account_enter_room(
                pool,
                account_id,
                str(event.get("room_id") or ""),
                demand_score=float(event.get("demand_score") or 0.0),
            )
            applied.append(event)
        elif event_type == "message":
            release = record_successful_message(pool, account_id, policy)
            if release:
                applied.append(release)
            else:
                applied.append(event)
        elif event_type == "release":
            release_account_with_cooldown(
                pool,
                account_id,
                policy,
                str(event.get("reason") or "policy_release"),
            )
            applied.append(event)
    return applied


def log_abnormal_account_alert(
    abnormal_ratio: float,
    threshold: float,
    *,
    triggered: bool,
) -> None:
    """异常账号占比超阈值时输出告警日志（可扩展钉钉等）。"""
    if not triggered:
        return
    logger.warning(
        "[调度决策][告警] 异常账号占比 %.1f%% 超过阈值 %.1f%%，请检查账号健康状态",
        abnormal_ratio * 100.0,
        threshold * 100.0,
    )
