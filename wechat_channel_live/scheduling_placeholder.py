# -*- coding: utf-8 -*-
"""
兼容模块名；**调度决策实现**见 ``wechat_channel_live.scheduling_engine``。

保留 ``SchedulingAllocationRequest`` 供旧代码引用；新集成请使用
``LiveRoomSchedulingInput`` + ``run_scheduling_cycle``。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import List

from wechat_channel_live.scheduling_engine import (
    LiveRoomSchedulingInput,
    SchedulingCycleResult,
    compute_abnormal_account_ratio,
    run_scheduling_cycle,
    wait_for_assignable_accounts,
)


@dataclass
class SchedulingAllocationRequest:
    """旧版占位请求体（仅 room id 列表）；生产请改为 ``List[LiveRoomSchedulingInput]``。"""

    room_ids: List[str]
    target_active_per_room: int = 2


def allocate_accounts_placeholder(request: SchedulingAllocationRequest) -> None:
    """已废弃：请使用 ``run_scheduling_cycle``。"""
    raise NotImplementedError(
        "allocate_accounts_placeholder 已废弃，请使用 wechat_channel_live.scheduling_engine.run_scheduling_cycle。"
        f" room_ids={request.room_ids}"
    )


__all__ = [
    "SchedulingAllocationRequest",
    "allocate_accounts_placeholder",
    "LiveRoomSchedulingInput",
    "SchedulingCycleResult",
    "compute_abnormal_account_ratio",
    "run_scheduling_cycle",
    "wait_for_assignable_accounts",
]
