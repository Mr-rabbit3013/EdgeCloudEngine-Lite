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


def process_due_pending_exits(
    pool: AccountPool,
    policy: AccountPolicyConfig,
    *,
    now: Optional[float] = None,
) -> List[dict]:
    """执行已到达计划时刻的退场，进入冷却。"""
    now = now or time.time()
    releases: List[dict] = []
    for account_id in pool.process_due_pending_exits(now=now):
        snap = pool.get_runtime_snapshot(account_id)
        reason = (snap.pending_exit_reason if snap else None) or "计划退场到期"
        logger.info(
            "%s 计划退场到期 账号=%s room=%s 原因=%s",
            _LOG,
            account_id,
            (snap.active_room_id if snap else None) or "-",
            reason,
        )
        releases.append(
            release_account_with_cooldown(pool, account_id, policy, reason)
        )
    if releases:
        logger.info("%s 本批执行退场 %d 个账号", _LOG, len(releases))
    elif any(
        s.active_room_id and s.pending_exit_at is not None
        for s in pool.iter_snapshots()
    ):
        logger.info("%s 有账号处于计划退场等待中，尚未到执行时刻", _LOG)
    return releases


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

    1. 执行已到期的计划退场（触发 + 随机延迟后真正退出并冷却）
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
    releases = process_due_pending_exits(pool, policy)
    scheduled = evaluate_and_schedule_exits(
        pool,
        policy,
        room_demand_scores=room_demand_scores,
        demand_score_recycle_delta=demand_score_recycle_delta,
    )
    # 延迟为 0 时同一轮调度内即可到期，再扫一次
    releases.extend(process_due_pending_exits(pool, policy))
    logger.info(
        "%s ===== 退场调度结束 ===== 执行退场=%d 登记计划=%d",
        _LOG,
        len([r for r in releases if r.get("released_at")]),
        len(scheduled),
    )
    return releases + scheduled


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


def mark_rpa_exit_live_room(
    pool: AccountPool,
    account_id: str,
    policy: AccountPolicyConfig,
    *,
    reason: str = "rpa_exit_live_room",
) -> Optional[dict]:
    """RPA 退场成功后，将仍在播的账号退出并进入冷却。"""
    snap = pool.get_runtime_snapshot(account_id)
    if snap is None or not snap.active_room_id:
        return None
    release = release_account_with_cooldown(pool, account_id, policy, reason)
    logger.info(
        "%s RPA 账号池退场 账号=%s room=%s",
        _LOG,
        account_id,
        release.get("room_id") or "-",
    )
    return release


def try_rpa_session_exit(
    pool: AccountPool,
    policy: AccountPolicyConfig,
    ui: Any,
    account_id: str,
    *,
    wait_pending: bool = True,
) -> Optional[dict]:
    """
    RPA 中途退场：触达条件 → 登记计划（含 0–60s 延迟）→ 到期后点退出并释放。

    返回 release dict 表示已完成真机+账号池退场；None 表示尚未到期或未在场。
    """
    snap = pool.get_runtime_snapshot(account_id)
    if snap is None or not snap.active_room_id:
        return None

    reason = check_session_release_reason(snap, policy)
    if reason and snap.pending_exit_at is None:
        schedule_account_exit(pool, account_id, policy, reason)
        snap = pool.get_runtime_snapshot(account_id)

    if snap is None or snap.pending_exit_at is None:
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

    from wechat_channel_live.rpa.appium_bootstrap import click_exit_live_room_ui

    exit_reason = snap.pending_exit_reason or "计划退场到期"
    click_exit_live_room_ui(ui)
    return mark_rpa_exit_live_room(
        pool,
        account_id,
        policy,
        reason=str(exit_reason),
    )


def execute_rpa_device_exit(
    pool: AccountPool,
    policy: AccountPolicyConfig,
    ui: Any,
    account_ids: List[str],
    *,
    device_id: str = "",
    ui_already_exited: bool = False,
) -> dict:
    """
    RPA 设备退场：真机点击退出坐标 → 默认执行成功 → 回写仍在播账号。

    ``ui_already_exited=True`` 时仅关闭 Appium（中途已点退出坐标）。
    返回 ``{"exit_live_room": {...}, "releases": [...]}``。
    """
    from wechat_channel_live.rpa.appium_bootstrap import (
        exit_live_room,
        shutdown_appium_session,
    )

    exit_result: dict = {"ok": False}
    releases: List[dict] = []
    logger.info(
        "%s ===== RPA 真机退场开始 ===== device=%s 账号=%s ui_already_exited=%s",
        _LOG,
        device_id or "-",
        ",".join(account_ids) or "-",
        ui_already_exited,
    )
    try:
        if ui_already_exited:
            shutdown_appium_session()
            exit_result = {"ok": True, "clicked": False, "skipped_ui": True}
        else:
            exit_result = exit_live_room(ui)
    except Exception as e:
        logger.exception(
            "%s RPA 真机退场失败 device=%s: %s",
            _LOG,
            device_id or "-",
            e,
        )
        exit_result = {"ok": False, "error": str(e)}

    if exit_result.get("ok"):
        for account_id in account_ids:
            release = mark_rpa_exit_live_room(
                pool,
                account_id,
                policy,
                reason="rpa_exit_live_room",
            )
            if release:
                releases.append(release)
        logger.info(
            "%s ===== RPA 真机退场成功 ===== device=%s clicked=%s "
            "账号池更新=%d",
            _LOG,
            device_id or "-",
            exit_result.get("clicked"),
            len(releases),
        )
    else:
        logger.warning(
            "%s ===== RPA 真机退场失败 ===== device=%s detail=%s",
            _LOG,
            device_id or "-",
            exit_result,
        )
    return {"exit_live_room": exit_result, "releases": releases}
