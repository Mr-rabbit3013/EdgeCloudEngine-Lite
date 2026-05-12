# -*- coding: utf-8 -*-
"""
[PLACEHOLDER] 调度决策引擎骨架（模块二 2.1 / 2.2 — Step2–5、多直播间、钉钉告警等）。

当前仅保留配置数据类，**不包含**可运行的分配循环；避免伪实现误导联调。
实现时请：独立进程/服务、可配置周期、超时、账号池与直播间评分对接。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import List


@dataclass
class SchedulingAllocationRequest:
    """PLACEHOLDER：一次调度周期输入（由采集层 + 账号池组装）。"""

    room_ids: List[str]
    target_active_per_room: int = 2


def allocate_accounts_placeholder(request: SchedulingAllocationRequest) -> None:
    """
    [PLACEHOLDER] Step3 分配决策。未实现。
    """
    raise NotImplementedError(
        "PLACEHOLDER: 调度分配未实现。见 wechat_channel_live/TODO_PLACEHOLDERS.txt "
        f"(rooms={request.room_ids})"
    )
