# -*- coding: utf-8 -*-
"""退场调度：在场时长/发言上限/需求分回落 → 计划退场 → 冷却。"""

from __future__ import annotations

import logging
import random
import time
from typing import Any, Dict, List, Optional

from wechat_channel_live.account_pool import AccountPool
from wechat_channel_live.config import AccountPolicyConfig
from wechat_channel_live.models import AccountRuntimeSnapshot

logger = logging.getLogger(__name__)

_LOG = "[调度决策][退场]"


def _presence_duration_sec(snap: AccountRuntimeSnapshot, now: float) -> Optional[float]:
    if snap.session_entered_at is None:
        return None
    return max(0.0, now - snap.session_entered_at)


from wechat_channel_live.session_timing import effective_presence_cap_sec


def _log_in_room_account_status(
    snap: AccountRuntimeSnapshot,
    policy: AccountPolicyConfig,
    *,
    now: Optional[float] = None,
) -> None:
    """输出单个在场账号的退场监控快照。"""
    now = now or time.time()
    duration_sec = _presence_duration_sec(snap, now)
    cap_sec, cap_label = effective_presence_cap_sec(snap, policy)
    session_cap = snap.session_message_cap or policy.max_messages_per_session
    if duration_sec is None:
        duration_text = "未知"
        remain_text = "-"
    else:
        duration_text = f"{duration_sec:.0f}s"
        remain_text = (
            f"{max(0.0, cap_sec - duration_sec):.0f}s"
            if cap_sec is not None
            else "-"
        )
    pending = (
        f"是(执行时刻={snap.pending_exit_at:.0f} 原因={snap.pending_exit_reason})"
        if snap.pending_exit_at is not None
        else "否"
    )
    logger.info(
        "%s 监控 账号=%s room=%s 在场=%s 上限=%s 剩余=%s "
        "发言=%d/%d 计划退场=%s",
        _LOG,
        snap.account_id,
        snap.active_room_id or "-",
        duration_text,
        cap_label,
        remain_text,
        snap.messages_this_session,
        session_cap,
        pending,
    )


def _sample_exit_delay_sec(
    policy: AccountPolicyConfig,
    rng: random.Random | None = None,
) -> float:
    r = rng or random
    lo = float(policy.exit_delay_sec_min)
    hi = float(policy.exit_delay_sec_max)
    if hi <= lo:
        return lo
    return r.uniform(lo, hi)


def release_account_with_cooldown(
    pool: AccountPool,
    account_id: str,
    policy: AccountPolicyConfig,
    reason: str,
) -> dict:
    """账号退出直播间并进入冷却（记录 last_exit_at）。"""
    snap = pool.get_runtime_snapshot(account_id)
    room_id = snap.active_room_id if snap else None
    pool.release_with_cooldown(
        account_id,
        policy.cooldown_after_exit_minutes,
        reason=reason,
    )
    logger.info(
        "%s 执行退场 账号=%s room=%s 原因=%s 冷却=%dmin",
        _LOG,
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
        "released_at": time.time(),
    }


def schedule_account_exit(
    pool: AccountPool,
    account_id: str,
    policy: AccountPolicyConfig,
    reason: str,
    *,
    rng: random.Random | None = None,
) -> Optional[dict]:
    """满足退场条件时登记计划退场：触发时刻 + 随机延迟（错峰）。"""
    delay_sec = _sample_exit_delay_sec(policy, rng=rng)
    execute_at = time.time() + delay_sec
    if not pool.schedule_pending_exit(
        account_id, execute_at=execute_at, reason=reason
    ):
        return None
    snap = pool.get_runtime_snapshot(account_id)
    logger.info(
        "%s 登记计划退场 账号=%s room=%s 原因=%s 延迟=%.1fs 执行时刻=%.0f",
        _LOG,
        account_id,
        (snap.active_room_id if snap else None) or "-",
        reason,
        delay_sec,
        execute_at,
    )
    return {
        "account_id": account_id,
        "room_id": snap.active_room_id if snap else None,
        "reason": reason,
        "delay_sec": round(delay_sec, 1),
        "execute_at": execute_at,
        "scheduled": True,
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
    if snap.pending_exit_at is not None:
        return None
    now = now or time.time()
    duration_sec = _presence_duration_sec(snap, now)
    if duration_sec is not None:
        cap_sec, cap_label = effective_presence_cap_sec(snap, policy)
        if cap_sec is not None and duration_sec >= cap_sec:
            return (
                f"在场时长超过上限 {cap_label}"
                f"（当前 {duration_sec:.0f}s）"
            )
    session_cap = snap.session_message_cap or policy.max_messages_per_session
    if snap.messages_this_session >= session_cap:
        return f"单场发言数达到上限 {session_cap} 条"
    return None


def check_demand_score_recycle_reason(
    snap: AccountRuntimeSnapshot,
    room_demand_scores: Dict[str, float],
    *,
    demand_score_recycle_delta: float,
) -> Optional[str]:
    """调度判定需求分回落，需回收账号给其他直播间。"""
    if not snap.active_room_id or snap.pending_exit_at is not None:
        return None
    latest = room_demand_scores.get(snap.active_room_id)
    entry_score = snap.session_demand_score_at_entry
    if latest is None or entry_score <= 0:
        return None
    delta = demand_score_recycle_delta
    if latest < entry_score - delta:
        return (
            f"直播间需求评分回落: {latest:.1f} < {entry_score:.1f} - {delta:.1f}，回收账号"
        )
    return None


def list_due_pending_exit_accounts(
    pool: AccountPool,
    *,
    now: Optional[float] = None,
) -> List[str]:
    """返回计划退场时刻已到、等待 RPA 真机执行的账号 ID（不修改账号池）。"""
    return pool.process_due_pending_exits(now=now)


def process_due_pending_exits(
    pool: AccountPool,
    policy: AccountPolicyConfig,
    *,
    now: Optional[float] = None,
) -> List[dict]:
    """
    扫描已到期的计划退场。

    仅记录日志，**不**释放账号池；账号状态仅在退场调度执行真机退场
    （``execute_due_live_room_exit`` → ``exit_live_room`` → ``mark_live_room_exit``）后变更。
    """
    now = now or time.time()
    due = list_due_pending_exit_accounts(pool, now=now)
    pending: List[dict] = []
    for account_id in due:
        snap = pool.get_runtime_snapshot(account_id)
        reason = (snap.pending_exit_reason if snap else None) or "计划退场到期"
        logger.info(
            "%s 计划退场到期 账号=%s room=%s 原因=%s（等待 RPA 真机执行，账号池保持在场）",
            _LOG,
            account_id,
            (snap.active_room_id if snap else None) or "-",
            reason,
        )
        pending.append(
            {
                "account_id": account_id,
                "room_id": snap.active_room_id if snap else None,
                "reason": reason,
                "due_pending_rpa": True,
            }
        )
    if pending:
        logger.info(
            "%s 本批 %d 个账号计划退场已到期，等待 RPA 执行",
            _LOG,
            len(pending),
        )
    elif any(
        s.active_room_id and s.pending_exit_at is not None
        for s in pool.iter_snapshots()
    ):
        logger.info("%s 有账号处于计划退场等待中，尚未到执行时刻", _LOG)
    return pending


def evaluate_and_schedule_exits(
    pool: AccountPool,
    policy: AccountPolicyConfig,
    *,
    room_demand_scores: Optional[Dict[str, float]] = None,
    demand_score_recycle_delta: Optional[float] = None,
    rng: random.Random | None = None,
) -> List[dict]:
    """扫描在场账号，满足任一退场条件则登记计划退场（含随机延迟）。"""
    delta = (
        demand_score_recycle_delta
        if demand_score_recycle_delta is not None
        else policy.demand_score_recycle_delta
    )
    scores = room_demand_scores or {}
    scheduled: List[dict] = []
    in_room = [s for s in pool.iter_snapshots() if s.active_room_id]
    logger.info("%s 扫描在场账号 %d 个", _LOG, len(in_room))
    for snap in in_room:
        _log_in_room_account_status(snap, policy)
        reason = check_session_release_reason(snap, policy)
        if reason is None and scores:
            reason = check_demand_score_recycle_reason(
                snap,
                scores,
                demand_score_recycle_delta=delta,
            )
        if not reason:
            logger.info(
                "%s 账号=%s 未触达退场条件，继续留在 room=%s",
                _LOG,
                snap.account_id,
                snap.active_room_id,
            )
            continue
        logger.info(
            "%s 触达退场条件 账号=%s room=%s 原因=%s",
            _LOG,
            snap.account_id,
            snap.active_room_id,
            reason,
        )
        entry = schedule_account_exit(
            pool, snap.account_id, policy, reason, rng=rng
        )
        if entry:
            scheduled.append(entry)
    if scheduled:
        logger.info("%s 本批登记计划退场 %d 个账号", _LOG, len(scheduled))
    return scheduled


def run_exit_scheduling_cycle(
    pool: AccountPool,
    policy: AccountPolicyConfig,
    *,
    room_demand_scores: Optional[Dict[str, float]] = None,
    demand_score_recycle_delta: Optional[float] = None,
) -> List[dict]:
    """
    每轮调度开始前执行退场调度：

    1. 扫描已到期的计划退场（仅日志，不释放账号池，等待 RPA 真机执行）
    2. 扫描在场账号，满足时长/发言/需求分回落则登记新的计划退场
    """
    pool.refresh_expired_cooldowns()
    if policy.max_presence_sec is not None and policy.max_presence_sec > 0:
        cap_label = f"{policy.max_presence_sec}s"
    else:
        cap_label = f"{policy.max_presence_minutes}min"
    logger.info(
        "%s ===== 退场调度开始 ===== 配置上限=%s 目标比例=%.0f%%~%.0f%% "
        "发言上限=%d 冷却=%dmin 退场延迟=%d~%ds",
        _LOG,
        cap_label,
        policy.presence_target_ratio_min * 100.0,
        policy.presence_target_ratio_max * 100.0,
        policy.max_messages_per_session,
        policy.cooldown_after_exit_minutes,
        policy.exit_delay_sec_min,
        policy.exit_delay_sec_max,
    )
    due_pending = process_due_pending_exits(pool, policy)
    scheduled = evaluate_and_schedule_exits(
        pool,
        policy,
        room_demand_scores=room_demand_scores,
        demand_score_recycle_delta=demand_score_recycle_delta,
    )
    # 延迟为 0 时同轮可能新到期，再扫一次（仍不释放账号池）
    for item in process_due_pending_exits(pool, policy):
        if not any(x.get("account_id") == item.get("account_id") for x in due_pending):
            due_pending.append(item)
    logger.info(
        "%s ===== 退场调度结束 ===== 到期待RPA=%d 登记计划=%d",
        _LOG,
        len(due_pending),
        len(scheduled),
    )
    return due_pending + scheduled


# 兼容旧名
run_pre_cycle_session_releases = run_exit_scheduling_cycle


def maybe_release_after_message(
    pool: AccountPool,
    account_id: str,
    policy: AccountPolicyConfig,
) -> Optional[dict]:
    """发言成功后检查是否触达单场上限或时长上限，必要时登记计划退场。"""
    snap = pool.get_runtime_snapshot(account_id)
    if snap is None:
        return None
    reason = check_session_release_reason(snap, policy)
    if not reason:
        return None
    logger.info(
        "%s 发言后触达退场条件 账号=%s room=%s 原因=%s",
        _LOG,
        account_id,
        snap.active_room_id,
        reason,
    )
    return schedule_account_exit(pool, account_id, policy, reason)


def mark_live_room_exit(
    pool: AccountPool,
    account_id: str,
    policy: AccountPolicyConfig,
    *,
    reason: str = "scheduled_live_room_exit",
) -> Optional[dict]:
    """真机退场成功后，释放账号池并进入冷却。"""
    snap = pool.get_runtime_snapshot(account_id)
    if snap is None or not snap.active_room_id:
        return None
    release = release_account_with_cooldown(pool, account_id, policy, reason)
    logger.info(
        "%s 账号池退场 账号=%s room=%s",
        _LOG,
        account_id,
        release.get("room_id") or "-",
    )
    return release


# 兼容旧名
mark_rpa_exit_live_room = mark_live_room_exit


def execute_due_live_room_exit(
    pool: AccountPool,
    policy: AccountPolicyConfig,
    ui: Any,
    account_id: str,
    *,
    wait_pending: bool = True,
    device_id: str = "",
) -> Optional[dict]:
    """
    退场调度：``pending_exit_at`` 到期时执行真机退场并释放账号池。

    真机退场 = 点击 ``live_room_outside_coordinate`` + ``shutdown_appium_session``。

    调用方须先 ``bootstrap_appium_for_exit``（不启动微信）；勿用 ``bootstrap_appium_to_live_search``。
    """
    snap = pool.get_runtime_snapshot(account_id)
    if snap is None or not snap.active_room_id or snap.pending_exit_at is None:
        return None

    now = time.time()
    if now < snap.pending_exit_at:
        if not wait_pending:
            remain = snap.pending_exit_at - now
            logger.info(
                "%s 账号=%s 计划退场等待中 剩余 %.1fs",
                _LOG,
                account_id,
                remain,
            )
            return None
        wait_sec = snap.pending_exit_at - now
        logger.info(
            "%s 退场延迟等待 %.1fs 账号=%s 原因=%s",
            _LOG,
            wait_sec,
            account_id,
            snap.pending_exit_reason or "-",
        )
        time.sleep(wait_sec)

    from wechat_channel_live.rpa.appium_bootstrap import exit_live_room

    exit_reason = snap.pending_exit_reason or "计划退场到期"
    exit_result = exit_live_room(
        ui,
        account_id=account_id,
        room_id=snap.active_room_id or "",
        device_id=device_id,
    )
    release = mark_live_room_exit(
        pool,
        account_id,
        policy,
        reason=str(exit_reason),
    )
    if release is not None:
        release = dict(release)
        release["exit_live_room"] = exit_result
    return release


def execute_due_live_room_exits_for_device(
    pool: AccountPool,
    policy: AccountPolicyConfig,
    ui: Any,
    account_ids: List[str],
    *,
    wait_pending: bool = False,
    device_id: str = "",
) -> List[dict]:
    """对设备绑定账号依次检查并执行到期的计划退场。"""
    due_ids = [
        aid
        for aid in account_ids
        if aid in set(list_due_pending_exit_accounts(pool))
    ]
    if not due_ids:
        return []

    releases: List[dict] = []
    for account_id in due_ids:
        release = execute_due_live_room_exit(
            pool,
            policy,
            ui,
            account_id,
            wait_pending=wait_pending,
            device_id=device_id,
        )
        if release:
            releases.append(release)
    return releases


# 兼容旧名
try_rpa_session_exit = execute_due_live_room_exit


def shutdown_rpa_appium_session(
    *,
    device_id: str = "",
) -> dict:
    """已弃用：RPA 周期内不再主动关闭 Appium，保持直播间连接等待续发。"""
    logger.info(
        "%s RPA 保持连接（不关闭 Appium）device=%s",
        _LOG,
        device_id or "-",
    )
    return {"ok": True, "session_kept": True}


def execute_rpa_device_exit(
    pool: AccountPool,
    policy: AccountPolicyConfig,
    ui: Any,
    account_ids: List[str],
    *,
    device_id: str = "",
    ui_already_exited: bool = False,
) -> dict:
    """兼容入口：RPA 结束保持直播间连接，不关闭 Appium。"""
    _ = (pool, policy, ui, account_ids, ui_already_exited)
    return {
        "session_kept": shutdown_rpa_appium_session(device_id=device_id),
        "releases": [],
    }
