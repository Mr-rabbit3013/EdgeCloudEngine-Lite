# -*- coding: utf-8 -*-
"""Step3 调度策略：需求评分 → 目标账号数 + 参与概率 P。"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from typing import Callable, List, Optional, Tuple

from wechat_channel_live.account_pool import AccountPool, AccountPoolEntry
from wechat_channel_live.config import (
    AccountPolicyConfig,
    DemandScoreConfig,
    SchedulingStrategyConfig,
    SchedulerLoopConfig,
    resolve_scheduling_strategy,
)
from wechat_channel_live.demand_scoring import demand_score_breakdown
from wechat_channel_live.interfaces import LiveMetricsSnapshot
from wechat_channel_live.models import Account, AccountHealth, LiveRoom, SchedulerAssignment
from wechat_channel_live.participation_probability import participation_probability_from_demand

logger = logging.getLogger(__name__)


@dataclass
class LiveRoomSchedulingInput:
    """单次调度周期内，一个直播间的输入状态。"""

    room: LiveRoom
    metrics: LiveMetricsSnapshot
    current_active_accounts: int
    target_active_accounts: int


@dataclass
class SchedulingCycleResult:
    """一次调度周期的输出。"""

    success: bool
    assignments: List[SchedulerAssignment] = field(default_factory=list)
    failure_reason: str = ""
    abnormal_account_ratio: float = 0.0
    abnormal_ratio_alert: bool = False


def compute_abnormal_account_ratio(pool: AccountPool) -> float:
    """异常账号占比（用于告警阈值校验）。"""
    entries = getattr(pool, "entries", None)
    if not entries:
        return 0.0
    abn = sum(1 for e in entries if e.snapshot.health == AccountHealth.ABNORMAL)
    return abn / len(entries)


def wait_for_assignable_accounts(
    pool: AccountPool,
    timeout_sec: float,
    *,
    room_ids: Optional[List[str]] = None,
    min_gap_between_messages_sec: float = 0.0,
    poll_interval_sec: float = 1.0,
) -> bool:
    """
    在 ``timeout_sec`` 内轮询账号池，直到出现可分配工作（新进房或同房间续发）或超时。
    """
    rooms = room_ids or []

    def _has_work() -> bool:
        return pool.has_continuation_or_new_assignable(
            rooms,
            min_gap_between_messages_sec=min_gap_between_messages_sec,
        )

    deadline = time.time() + max(0.0, timeout_sec)
    while time.time() < deadline:
        if _has_work():
            return True
        time.sleep(max(0.1, poll_interval_sec))
    return _has_work()


def _room_slots_needed(r: LiveRoomSchedulingInput, max_per_room: int) -> int:
    """本轮新进房缺口：策略目标活跃数，且不超过 ``max_accounts_per_room`` 单房上限。"""
    cap_target = min(r.target_active_accounts, max_per_room)
    return max(0, cap_target - r.current_active_accounts)


def _assign_new_enters_spread_first(
    scored: List[Tuple[float, LiveRoomSchedulingInput, float, str, int]],
    available: List[AccountPoolEntry],
    *,
    max_per_room: int,
    strategy_cfg: SchedulingStrategyConfig,
    resolve_device: Optional[Callable[[str], Optional[str]]] = None,
) -> Tuple[List[SchedulerAssignment], int]:
    """
    新进房分配：先按需求分轮询，保证每个直播间至少 1 人（有账号时）；
    再在单房上限 ``max_per_room`` 内按需求分从高到低继续补足。
    """
    needs: List[Tuple[float, LiveRoomSchedulingInput, float, str, int, int]] = []
    for score, r, p, band, target in scored:
        need = _room_slots_needed(r, max_per_room)
        if need > 0:
            needs.append((score, r, p, band, target, need))

    assignments: List[SchedulerAssignment] = []
    ai = 0
    n_avail = len(available)

    def _append_one(score: float, r: LiveRoomSchedulingInput) -> None:
        nonlocal ai
        if ai >= n_avail:
            return
        entry = available[ai]
        ai += 1
        snap = entry.snapshot
        nick = snap.display_nickname or snap.account_id
        prob = participation_probability_from_demand(
            score,
            strategy_cfg,
            max_accounts_per_room=max_per_room,
        )
        device_label = resolve_device(snap.account_id) if resolve_device else None
        assignments.append(
            SchedulerAssignment(
                account=Account(id=snap.account_id, nickname=nick),
                room=r.room,
                room_demand_score=score,
                participation_prob=prob,
            )
        )
        logger.info(
            "[调度决策][Step3] 分配 account=%s → room=%s device=%s P=%.2f",
            snap.account_id,
            r.room.id,
            device_label or "-",
            prob,
        )

    if not needs or n_avail <= 0:
        return assignments, sum(item[5] for item in needs)

    # 第一轮：每个有缺口的直播间先分 1 人（按需求分从高到低）
    for i, (score, r, p, band, target, need) in enumerate(needs):
        if ai >= n_avail:
            break
        _append_one(score, r)
        needs[i] = (score, r, p, band, target, need - 1)

    # 后续轮：按需求分轮询补足，直至账号用尽或各房达到策略目标/单房上限
    while ai < n_avail and any(n > 0 for *_, n in needs):
        for i, row in enumerate(needs):
            if ai >= n_avail:
                break
            score, r, p, band, target, need = row
            if need <= 0:
                continue
            _append_one(score, r)
            needs[i] = (score, r, p, band, target, need - 1)

    remaining = sum(n for *_, n in needs)
    return assignments, remaining


def run_scheduling_cycle(
    rooms: List[LiveRoomSchedulingInput],
    pool: AccountPool,
    *,
    demand_cfg: Optional[DemandScoreConfig] = None,
    loop_cfg: Optional[SchedulerLoopConfig] = None,
    strategy_cfg: Optional[SchedulingStrategyConfig] = None,
    account_policy: Optional[AccountPolicyConfig] = None,
    resolve_device: Optional[Callable[[str], Optional[str]]] = None,
) -> SchedulingCycleResult:
    """
    执行一次完整调度判断：Step2 筛选 + 超时等待 + Step3 分配。

    Step3 新进房：先按需求分轮询保证各直播间至少 1 人，再在 ``max_accounts_per_room``
    单房上限内按需求分补足；``max_accounts_per_room`` 仅为单房设备上限，非「每房必须先满员」。

    - 若所有直播间 ``slots_needed`` 总和为 0，直接返回 ``success=True`` 且 ``assignments`` 为空。
    - 若在 ``decision_timeout_sec`` 内始终无可分配账号，``success=False``。
    - 若账号不足以填满全部缺口，仍返回已分配列表，``failure_reason`` 说明缺口数量。
    """
    demand_cfg = demand_cfg or DemandScoreConfig()
    loop_cfg = loop_cfg or SchedulerLoopConfig()
    strategy_cfg = strategy_cfg or SchedulingStrategyConfig()
    policy = account_policy or AccountPolicyConfig()
    min_gap_sec = policy.min_gap_between_messages_minutes * 60.0
    m_cap = loop_cfg.max_accounts_per_room
    room_ids = [r.room.id for r in rooms]

    abnormal_ratio = compute_abnormal_account_ratio(pool)
    alert = abnormal_ratio >= loop_cfg.abnormal_account_ratio_alert_threshold
    if alert:
        logger.warning(
            "[调度决策][告警] 异常账号占比 %.1f%% 超过阈值 %.1f%%",
            abnormal_ratio * 100.0,
            loop_cfg.abnormal_account_ratio_alert_threshold * 100.0,
        )

    available_now = pool.available_for_assign()
    continuation_by_room = pool.continuation_assignable_for_rooms(
        room_ids,
        min_gap_between_messages_sec=min_gap_sec,
    )
    continuation_total = sum(len(v) for v in continuation_by_room.values())
    logger.info(
        "[调度决策][Step2] 新进房可用=%d 同房间续发=%d 总账号=%d decision_timeout=%.0fs "
        "abnormal_ratio=%.2f alert=%s min_gap=%.0fs",
        len(available_now),
        continuation_total,
        len(getattr(pool, "entries", []) or []),
        loop_cfg.decision_timeout_sec,
        abnormal_ratio,
        alert,
        min_gap_sec,
    )

    scored: List[Tuple[float, LiveRoomSchedulingInput, float, str, int]] = []
    for r in rooms:
        breakdown = demand_score_breakdown(r.metrics, demand_cfg)
        score = float(breakdown["demand_score"])
        target, p, band = resolve_scheduling_strategy(score, m_cap, strategy_cfg)
        r.target_active_accounts = target
        need = _room_slots_needed(r, m_cap)
        scored.append((score, r, p, band, target))
        logger.info(
            "[调度决策][Step1→3] room=%s name=%s demand_score=%.2f band=%s "
            "评论率得分=%.2f 点赞率得分=%.2f 在线人数得分=%.2f "
            "target=%d P=%.2f active=%d need=%d max_per_room=%d",
            r.room.id,
            r.room.name,
            score,
            band,
            breakdown["score_comment"],
            breakdown["score_like"],
            breakdown["score_online"],
            target,
            p,
            r.current_active_accounts,
            need,
            m_cap,
        )

    total_need = sum(_room_slots_needed(r, m_cap) for _, r, _, _, _ in scored)
    if total_need <= 0 and continuation_total <= 0:
        if not rooms:
            logger.info("[调度决策][Step3] 无在线直播间，跳过分配")
        else:
            logger.info(
                "[调度决策][Step3] 无新进房缺口且无可续发账号（已满员/发言间隔/日上限），跳过分配"
            )
        return SchedulingCycleResult(
            success=True,
            assignments=[],
            abnormal_account_ratio=abnormal_ratio,
            abnormal_ratio_alert=alert,
        )

    if not wait_for_assignable_accounts(
        pool,
        loop_cfg.decision_timeout_sec,
        room_ids=room_ids,
        min_gap_between_messages_sec=min_gap_sec,
    ):
        logger.warning(
            "[调度决策] 失败: %.0fs 内无可用账号",
            loop_cfg.decision_timeout_sec,
        )
        return SchedulingCycleResult(
            success=False,
            failure_reason=f"{loop_cfg.decision_timeout_sec:.0f}s 内无可用账号，本次调度跳过",
            abnormal_account_ratio=abnormal_ratio,
            abnormal_ratio_alert=alert,
        )

    continuation_by_room = pool.continuation_assignable_for_rooms(
        room_ids,
        min_gap_between_messages_sec=min_gap_sec,
    )

    scored.sort(key=lambda x: x[0], reverse=True)

    available: List[AccountPoolEntry] = list(pool.available_for_assign_rotated())
    assignments, slots_still_needed = _assign_new_enters_spread_first(
        scored,
        available,
        max_per_room=m_cap,
        strategy_cfg=strategy_cfg,
        resolve_device=resolve_device,
    )

    assigned_ids = {a.account.id for a in assignments}
    for score, r, p, band, target in scored:
        for entry in continuation_by_room.get(r.room.id, []):
            snap = entry.snapshot
            if snap.account_id in assigned_ids:
                continue
            nick = snap.display_nickname or snap.account_id
            prob = participation_probability_from_demand(
                score,
                strategy_cfg,
                max_accounts_per_room=m_cap,
            )
            device_label = resolve_device(snap.account_id) if resolve_device else None
            assignments.append(
                SchedulerAssignment(
                    account=Account(id=snap.account_id, nickname=nick),
                    room=r.room,
                    room_demand_score=score,
                    participation_prob=prob,
                    continuation=True,
                )
            )
            assigned_ids.add(snap.account_id)
            logger.info(
                "[调度决策][Step3] 续发 account=%s → room=%s device=%s P=%.2f（已在直播间）",
                snap.account_id,
                r.room.id,
                device_label or "-",
                prob,
            )

    missing = slots_still_needed
    failure_reason = ""
    if missing > 0:
        failure_reason = (
            f"可用账号不足，尚缺 {missing} 个新进房名额；"
            f"已优先保障各直播间至少 1 人后按需求分补足（单房上限 {m_cap}）"
        )
        logger.warning("[调度决策] 部分缺口未满足: missing=%d assigned=%d", missing, len(assignments))

    success = bool(assignments)
    if not success:
        failure_reason = failure_reason or "无可用账号完成分配"
        logger.warning("[调度决策] 失败: %s", failure_reason)
    else:
        logger.info("[调度决策] 成功: assignments=%d", len(assignments))

    return SchedulingCycleResult(
        success=success,
        assignments=assignments,
        failure_reason=failure_reason,
        abnormal_account_ratio=abnormal_ratio,
        abnormal_ratio_alert=alert,
    )
