# -*- coding: utf-8 -*-
"""与采集层、RPA 执行层对接的协议。"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol, runtime_checkable


@dataclass
class LiveMetricsSnapshot:
    """视频号助手数据大屏近 5min 趋势（P0 + 可选 P1）。"""

    room_id: str
    avg_online_users: float = 0.0
    comments_5m: int = 0
    likes_5m: int = 0
    comment_rate: float = 0.0
    like_rate: float = 0.0
    heat_total: float = 0.0
    exposure_users: int = 0
    new_follows_5m: int = 0


@runtime_checkable
class BehaviorAExecutor(Protocol):
    """由业务侧用 Appium / auto_engine_client 实现。"""

    def like_live(self, room_id: str, account_id: str) -> bool: ...

    def follow_anchor(self, room_id: str, account_id: str) -> bool: ...

    def share_to_friend(self, room_id: str, account_id: str) -> bool: ...

    def send_comment(self, room_id: str, account_id: str, text: str) -> bool: ...
