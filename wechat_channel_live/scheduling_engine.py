# -*- coding: utf-8 -*-
"""
2.2 水军调度系统 — 调度决策引擎（可嵌入独立服务）。

实现规格中的 Step1（调用 ``demand_scoring``）、Step2（账号池可用性）、Step3（按需求评分优先分配）、
以及「决策超时内无可用账号则本轮失败」的等待逻辑。

数据采集（视频号助手大屏）仍由 ``collector_channel_metrics`` 对接；本模块只消费 ``LiveMetricsSnapshot``。
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import List, Optional, Tuple

from wechat_channel_live.account_pool import AccountPool, AccountPoolEntry
from wechat_channel_live.config import BehaviorAConfig, DemandScoreConfig, SchedulerLoopConfig
from wechat_channel_live.demand_scoring import compute_demand_score
from wechat_channel_live.interfaces import LiveMetricsSnapshot
from wechat_channel_live.models import Account, AccountHealth, LiveRoom, SchedulerAssignment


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


def _participation_from_demand(score: float, behavior_cfg: BehaviorAConfig) -> float:
    """需求评分越高，参与互动概率在 [base, max] 间线性升高。"""
    hi = max(behavior_cfg.demand_score_for_max_p, 1e-6)
    t = max(0.0, min(1.0, score / hi))
    return behavior_cfg.participation_probability_base + t * (
        behavior_cfg.participation_probability_max - behavior_cfg.participation_probability_base
    )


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
    behavior_cfg: Optional[BehaviorAConfig] = None,
) -> SchedulingCycleResult:
    """
    执行一次完整调度判断：Step2 筛选 + 超时等待 + Step3 按需求评分优先分配。

    - 若所有直播间 ``slots_needed`` 总和为 0，直接返回 ``success=True`` 且 ``assignments`` 为空。
    - 若在 ``decision_timeout_sec`` 内始终无可分配账号，``success=False``。
    - 若账号不足以填满全部缺口，仍返回已分配列表，``failure_reason`` 说明缺口数量（高需求房间已优先）。
    """
    demand_cfg = demand_cfg or DemandScoreConfig()
    loop_cfg = loop_cfg or SchedulerLoopConfig()
    behavior_cfg = behavior_cfg or BehaviorAConfig()

    abnormal_ratio = compute_abnormal_account_ratio(pool)
    alert = abnormal_ratio >= loop_cfg.abnormal_account_ratio_alert_threshold

    total_need = sum(_room_slots_needed(r, loop_cfg.max_accounts_per_room) for r in rooms)
    if total_need <= 0:
        return SchedulingCycleResult(
            success=True,
            assignments=[],
            abnormal_account_ratio=abnormal_ratio,
            abnormal_ratio_alert=alert,
        )

    if not wait_for_assignable_accounts(pool, loop_cfg.decision_timeout_sec):
        return SchedulingCycleResult(
            success=False,
            failure_reason=f"{loop_cfg.decision_timeout_sec:.0f}s 内无可用账号，本次调度跳过",
            abnormal_account_ratio=abnormal_ratio,
            abnormal_ratio_alert=alert,
        )

    scored: List[Tuple[float, LiveRoomSchedulingInput]] = []
    for r in rooms:
        score = compute_demand_score(r.metrics, demand_cfg)
        scored.append((score, r))
    scored.sort(key=lambda x: x[0], reverse=True)

    available: List[AccountPoolEntry] = list(pool.available_for_assign())
    assignments: List[SchedulerAssignment] = []
    ai = 0

    for score, r in scored:
        need = _room_slots_needed(r, loop_cfg.max_accounts_per_room)
        p = _participation_from_demand(score, behavior_cfg)
        while need > 0 and ai < len(available):
            entry = available[ai]
            ai += 1
            snap = entry.snapshot
            nick = snap.display_nickname or snap.account_id
            assignments.append(
                SchedulerAssignment(
                    account=Account(id=snap.account_id, nickname=nick),
                    room=r.room,
                    room_demand_score=score,
                    participation_prob=p,
                )
            )
            need -= 1

    missing = total_need - len(assignments)
    failure_reason = ""
    if missing > 0:
        failure_reason = f"可用账号不足，尚缺 {missing} 个；已按需求评分从高到低优先保障"

    success = bool(assignments)
    if not success:
        failure_reason = failure_reason or "无可用账号完成分配"

    return SchedulingCycleResult(
        success=success,
        assignments=assignments,
        failure_reason=failure_reason,
        abnormal_account_ratio=abnormal_ratio,
        abnormal_ratio_alert=alert,
    )
