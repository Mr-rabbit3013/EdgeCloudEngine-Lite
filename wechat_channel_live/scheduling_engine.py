# -*- coding: utf-8 -*-
"""Step3 调度策略：需求评分 → 目标账号数 + 参与概率 P。"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from typing import Callable, List, Optional, Tuple

from wechat_channel_live.account_pool import AccountPool, AccountPoolEntry
from wechat_channel_live.config import (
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
    poll_interval_sec: float = 1.0,
) -> bool:
    """
    在 ``timeout_sec`` 内轮询账号池，直到出现至少一个可分配账号或超时。

    对应需求：决策超时（默认 60s）内若仍无可用账号，则本轮调度失败。
    """
    deadline = time.time() + max(0.0, timeout_sec)
    while time.time() < deadline:
        if pool.available_for_assign():
            return True
        time.sleep(max(0.1, poll_interval_sec))
    return bool(pool.available_for_assign())


def _room_slots_needed(r: LiveRoomSchedulingInput, max_per_room: int) -> int:
    cap_target = min(r.target_active_accounts, max_per_room)
    return max(0, cap_target - r.current_active_accounts)


def run_scheduling_cycle(
    rooms: List[LiveRoomSchedulingInput],
    pool: AccountPool,
    *,
    demand_cfg: Optional[DemandScoreConfig] = None,
    loop_cfg: Optional[SchedulerLoopConfig] = None,
    strategy_cfg: Optional[SchedulingStrategyConfig] = None,
    resolve_device: Optional[Callable[[str], Optional[str]]] = None,
) -> SchedulingCycleResult:
    """
    执行一次完整调度判断：Step2 筛选 + 超时等待 + Step3 按需求评分优先分配。

    - 若所有直播间 ``slots_needed`` 总和为 0，直接返回 ``success=True`` 且 ``assignments`` 为空。
    - 若在 ``decision_timeout_sec`` 内始终无可分配账号，``success=False``。
    - 若账号不足以填满全部缺口，仍返回已分配列表，``failure_reason`` 说明缺口数量（高需求房间已优先）。
    """
    demand_cfg = demand_cfg or DemandScoreConfig()
    loop_cfg = loop_cfg or SchedulerLoopConfig()
    strategy_cfg = strategy_cfg or SchedulingStrategyConfig()
    m_cap = loop_cfg.max_accounts_per_room

    abnormal_ratio = compute_abnormal_account_ratio(pool)
    alert = abnormal_ratio >= loop_cfg.abnormal_account_ratio_alert_threshold
    if alert:
        logger.warning(
            "[调度决策][告警] 异常账号占比 %.1f%% 超过阈值 %.1f%%",
            abnormal_ratio * 100.0,
            loop_cfg.abnormal_account_ratio_alert_threshold * 100.0,
        )

    available_now = pool.available_for_assign()
    logger.info(
        "[调度决策][Step2] 可用账号=%d/%d decision_timeout=%.0fs abnormal_ratio=%.2f alert=%s",
        len(available_now),
        len(getattr(pool, "entries", []) or []),
        loop_cfg.decision_timeout_sec,
        abnormal_ratio,
        alert,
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
            "target=%d P=%.2f active=%d need=%d cap=%d",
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
    if total_need <= 0:
        if not rooms:
            logger.info("[调度决策][Step3] 无在线直播间，跳过分配")
        else:
            logger.info("[调度决策][Step3] 所有直播间无需补充账号（策略目标已满或为 0），跳过分配")
        return SchedulingCycleResult(
            success=True,
            assignments=[],
            abnormal_account_ratio=abnormal_ratio,
            abnormal_ratio_alert=alert,
        )

    if not wait_for_assignable_accounts(pool, loop_cfg.decision_timeout_sec):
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

    scored.sort(key=lambda x: x[0], reverse=True)

    available: List[AccountPoolEntry] = list(pool.available_for_assign_rotated())
    assignments: List[SchedulerAssignment] = []
    ai = 0

    for score, r, p, band, target in scored:
        need = _room_slots_needed(r, m_cap)
        while need > 0 and ai < len(available):
            entry = available[ai]
            ai += 1
            snap = entry.snapshot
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
                )
            )
            logger.info(
                "[调度决策][Step3] 分配 account=%s → room=%s device=%s P=%.2f",
                snap.account_id,
                r.room.id,
                device_label or "-",
                prob,
            )
            need -= 1

    missing = total_need - len(assignments)
    failure_reason = ""
    if missing > 0:
        failure_reason = f"可用账号不足，尚缺 {missing} 个；已按需求评分从高到低优先保障"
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
