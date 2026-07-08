# -*- coding: utf-8 -*-
"""行为 A 触发前置条件、参与概率 P 掷骰。"""

from __future__ import annotations

import logging
import random
import time
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Union

from wechat_channel_live.config import (
    BehaviorAConfig,
    SchedulingStrategyConfig,
    resolve_scheduling_strategy,
)
from wechat_channel_live.models import AccountHealth, BehaviorAContext

logger = logging.getLogger(__name__)


@dataclass
class RpaParticipationGateResult:
    """Step3 参与概率 P 掷骰结果（决定是否执行 RPA）。"""

    account_id: str
    room_id: str
    participation_prob: float
    roll: float
    execute_rpa: bool
    nickname: str = ""
    room_name: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return {
            "account_id": self.account_id,
            "nickname": self.nickname,
            "room_id": self.room_id,
            "room_name": self.room_name,
            "participation_prob": round(self.participation_prob, 4),
            "roll": round(self.roll, 4),
            "execute_rpa": self.execute_rpa,
        }


@dataclass
class TriggerCheck:
    ok: bool
    reason: str = ""


def participation_probability(
    demand_score: float,
    cfg: SchedulingStrategyConfig | None = None,
    *,
    max_accounts_per_room: int = 2,
) -> float:
    """由需求评分查调度策略表得到参与概率 P。"""
    _, p, _ = resolve_scheduling_strategy(demand_score, max_accounts_per_room, cfg)
    return p


def preconditions_proactive_a(ctx: BehaviorAContext, cfg: BehaviorAConfig) -> TriggerCheck:
    acc = ctx.account
    room = ctx.room
    if not acc.enabled or acc.health != AccountHealth.NORMAL:
        return TriggerCheck(False, "account_not_available")
    if acc.messages_today >= acc.daily_message_cap:
        return TriggerCheck(False, "daily_cap")
    if acc.messages_this_session >= acc.session_message_cap:
        return TriggerCheck(False, "session_cap")
    min_gap_sec = cfg.min_interval_between_messages_sec
    if min_gap_sec > 0 and acc.last_own_message_monotonic > 0:
        elapsed = time.monotonic() - acc.last_own_message_monotonic
        if elapsed < min_gap_sec:
            return TriggerCheck(False, "min_message_gap")
    if room.demand_score < cfg.min_demand_score_to_act:
        return TriggerCheck(False, "demand_score_low")
    if cfg.danmu_density_threshold > 0 and room.danmu_density_metric > cfg.danmu_density_threshold:
        return TriggerCheck(False, "danmu_not_sparse")
    if acc.seconds_since_last_message_global < cfg.recent_shuijun_speech_window_sec:
        return TriggerCheck(False, "recent_shuijun_speech")
    return TriggerCheck(True, "")


def preconditions_reactive_b(
    ctx: BehaviorAContext,
    cfg: Any,
    *,
    ignore_min_gap: bool = False,
) -> TriggerCheck:
    """行为 B/C：账号在场、未达上限、发言间隔满足（不要求 danmu 稀疏等 A 专属条件）。"""
    acc = ctx.account
    if not acc.enabled or acc.health != AccountHealth.NORMAL:
        return TriggerCheck(False, "account_not_available")
    if not acc.active_room_id or acc.active_room_id != ctx.room.room_id:
        return TriggerCheck(False, "not_in_room")
    if acc.messages_today >= acc.daily_message_cap:
        return TriggerCheck(False, "daily_cap")
    if acc.messages_this_session >= acc.session_message_cap:
        return TriggerCheck(False, "session_cap")
    if not ignore_min_gap:
        min_gap_sec = cfg.min_interval_between_messages_sec
        if min_gap_sec > 0 and acc.last_own_message_monotonic > 0:
            elapsed = time.monotonic() - acc.last_own_message_monotonic
            if elapsed < min_gap_sec:
                return TriggerCheck(False, "min_message_gap")
    return TriggerCheck(True, "")


def roll_participate(
    demand_score: float,
    *,
    participation_cfg: SchedulingStrategyConfig | None = None,
    participation_prob: float | None = None,
    max_accounts_per_room: int = 2,
    rng: random.Random | None = None,
) -> bool:
    """
    独立伯努利掷骰：是否参与互动。

    若已传入 Step3 配置的 ``participation_prob`` 则直接使用；否则按需求评分查分段表。
    """
    p = resolve_participation_prob(
        demand_score,
        participation_cfg=participation_cfg,
        participation_prob=participation_prob,
        max_accounts_per_room=max_accounts_per_room,
    )
    r = rng or random
    return r.random() < p


def resolve_participation_prob(
    demand_score: float,
    *,
    participation_cfg: SchedulingStrategyConfig | None = None,
    participation_prob: float | None = None,
    max_accounts_per_room: int = 2,
) -> float:
    """解析参与概率 P（0~1）。"""
    if participation_prob is not None:
        return max(0.0, min(1.0, participation_prob))
    return participation_probability(
        demand_score,
        participation_cfg,
        max_accounts_per_room=max_accounts_per_room,
    )


def roll_behavior_participation(
    behavior: str,
    *,
    account_id: str,
    room_id: str,
    participation_prob: float,
    nickname: str = "",
    room_name: str = "",
    effective_prob: Optional[float] = None,
    rng: random.Random | None = None,
) -> tuple[bool, float, float]:
    """
    行为 A/B/C 各自按（有效）参与概率 P 独立掷骰。

    返回 ``(是否命中, roll, 使用的P)``。
    """
    base_p = max(0.0, min(1.0, float(participation_prob)))
    p = max(0.0, min(1.0, float(effective_prob))) if effective_prob is not None else base_p
    r = rng or random
    roll = r.random()
    hit = roll < p
    nick_label = nickname or account_id
    room_label = room_name or room_id
    beh = (behavior or "?").upper()
    verdict = "命中，尝试执行" if hit else "未命中，跳过"
    p_note = f" P={p:.2f}" if effective_prob is not None and effective_prob != base_p else f" P={p:.2f}"
    logger.info(
        "[调度决策][RPA][参与概率P][行为%s] 账号=%s 直播间=%s(%s)%s roll=%.4f → %s",
        beh,
        nick_label,
        room_label,
        room_id,
        p_note,
        roll,
        verdict,
    )
    return hit, roll, p


def roll_rpa_execution(
    *,
    account_id: str,
    room_id: str,
    participation_prob: float,
    nickname: str = "",
    room_name: str = "",
    rng: random.Random | None = None,
) -> RpaParticipationGateResult:
    """（兼容）按 P 掷骰；新流程请用 ``roll_behavior_participation`` 对 A/B/C 分别掷骰。"""
    p = max(0.0, min(1.0, float(participation_prob)))
    r = rng or random
    roll = r.random()
    execute = roll < p
    nick_label = nickname or account_id
    room_label = room_name or room_id
    verdict = "命中，执行 RPA" if execute else "未命中，跳过 RPA"
    logger.info(
        "[调度决策][RPA][参与概率P] 账号=%s 直播间=%s(%s) P=%.2f roll=%.4f → %s",
        nick_label,
        room_label,
        room_id,
        p,
        roll,
        verdict,
    )
    return RpaParticipationGateResult(
        account_id=account_id,
        room_id=room_id,
        participation_prob=p,
        roll=roll,
        execute_rpa=execute,
        nickname=nickname,
        room_name=room_name,
    )


def log_rpa_participation_gate_summary(
    gates: List[Union[RpaParticipationGateResult, Dict[str, Any]]],
    *,
    cycle_index: Optional[int] = None,
    device_id: Optional[str] = None,
) -> None:
    """输出 P 掷骰汇总（仅合计行，明细见 ``roll_rpa_execution``）。"""
    if not gates:
        return

    passed = sum(
        1
        for gate in gates
        if (gate.execute_rpa if isinstance(gate, RpaParticipationGateResult) else gate.get("execute_rpa"))
    )
    skipped = len(gates) - passed
    scope_parts: List[str] = []
    if cycle_index is not None:
        scope_parts.append(f"周期 #{cycle_index}")
    if device_id:
        scope_parts.append(f"设备 {device_id}")
    scope = " ".join(scope_parts) if scope_parts else "本轮"
    logger.info(
        "[调度决策][RPA][参与概率P] %s 汇总: %d 条分配，命中 %d 条，跳过 %d 条",
        scope,
        len(gates),
        passed,
        skipped,
    )
