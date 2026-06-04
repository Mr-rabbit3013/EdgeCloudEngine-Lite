# -*- coding: utf-8 -*-
"""账号策略 enforcement：进场、发言计数、事件合并（退场调度见 ``exit_scheduler``）。"""

from __future__ import annotations

import logging
from typing import List

from wechat_channel_live.account_pool import AccountPool
from wechat_channel_live.config import AccountPolicyConfig
from wechat_channel_live.exit_scheduler import (
    maybe_release_after_message,
    release_account_with_cooldown,
)

logger = logging.getLogger(__name__)

# 兼容旧 import 路径
from wechat_channel_live.exit_scheduler import (  # noqa: E402, F401
    check_demand_score_recycle_reason,
    check_session_release_reason,
    evaluate_and_schedule_exits,
    execute_due_live_room_exit,
    execute_due_live_room_exits_for_device,
    execute_rpa_device_exit,
    mark_live_room_exit,
    mark_rpa_exit_live_room,
    process_due_pending_exits,
    run_exit_scheduling_cycle,
    run_pre_cycle_session_releases,
    schedule_account_exit,
    shutdown_rpa_appium_session,
    try_rpa_session_exit,
)


def mark_account_enter_room(
    pool: AccountPool,
    account_id: str,
    room_id: str,
    *,
    demand_score: float = 0.0,
    policy: AccountPolicyConfig | None = None,
) -> None:
    """记录账号进场（含单场计数清零、进场时间与在场目标采样）。"""
    from wechat_channel_live.session_timing import sample_presence_target_sec

    presence_target_sec = None
    snap = pool.get_runtime_snapshot(account_id)
    if policy is not None and snap is not None:
        presence_target_sec = sample_presence_target_sec(snap, policy)
    pool.mark_enter_room(
        account_id,
        room_id,
        demand_score_at_entry=demand_score,
        presence_target_sec=presence_target_sec,
    )
    from wechat_channel_live.timeline_daily import note_pool_enter

    note_pool_enter()
    logger.info(
        "[调度决策][账号策略] 账号=%s 进入直播间=%s demand_score=%.2f "
        "在场目标=%s",
        account_id,
        room_id,
        demand_score,
        f"{presence_target_sec:.0f}s" if presence_target_sec else "-",
    )


def record_successful_message(
    pool: AccountPool,
    account_id: str,
    policy: AccountPolicyConfig,
):
    """成功发言后更新计数，并在触达上限时登记计划退场。"""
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
            if event.get("scheduled"):
                execute_at = event.get("execute_at")
                if execute_at is not None:
                    pool.schedule_pending_exit(
                        account_id,
                        execute_at=float(execute_at),
                        reason=str(event.get("reason") or "policy_schedule"),
                    )
            else:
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
