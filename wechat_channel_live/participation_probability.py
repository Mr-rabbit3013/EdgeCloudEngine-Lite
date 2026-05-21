# -*- coding: utf-8 -*-
"""
Step3 调度策略：需求评分 → 目标活跃账号数 + 参与概率 P。

文档分段（M 为单直播间活跃账号上限）：
  ≥80 → M 个，P=80%
  60–79 → M 个，P=65%
  40–59 → min(M,1) 个，P=50%
  20–39 → min(M,1) 个，P=25%
  <20 → 0 个，P=0%
"""

from __future__ import annotations

import logging
from typing import Dict

from wechat_channel_live.config import SchedulingStrategyConfig, resolve_scheduling_strategy

logger = logging.getLogger(__name__)


def participation_probability_from_demand(
    demand_score: float,
    cfg: SchedulingStrategyConfig | None = None,
    *,
    max_accounts_per_room: int = 2,
) -> float:
    return participation_probability_breakdown(
        demand_score,
        cfg,
        max_accounts_per_room=max_accounts_per_room,
    )["probability"]


def participation_probability_breakdown(
    demand_score: float,
    cfg: SchedulingStrategyConfig | None = None,
    *,
    max_accounts_per_room: int = 2,
) -> Dict[str, float | str | int]:
    target, p, label = resolve_scheduling_strategy(
        demand_score,
        max_accounts_per_room,
        cfg,
    )
    return {
        "demand_score": float(demand_score),
        "target_active_accounts": target,
        "probability": p,
        "band": label,
    }


def log_participation_probability(
    *,
    live_id: str,
    room_name: str,
    account_id: str,
    demand_score: float,
    cfg: SchedulingStrategyConfig | None = None,
    max_accounts_per_room: int = 2,
) -> float:
    """解析 Step3 参与概率 P（不重复打日志，分配日志见 scheduling_engine）。"""
    return participation_probability_from_demand(
        demand_score,
        cfg,
        max_accounts_per_room=max_accounts_per_room,
    )
