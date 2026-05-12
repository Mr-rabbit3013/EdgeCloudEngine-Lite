# -*- coding: utf-8 -*-
"""运行时快照：账号、直播间、行为上下文。"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum


class AccountHealth(str, Enum):
    NORMAL = "normal"
    COOLING = "cooling"
    ABNORMAL = "abnormal"


@dataclass
class AccountRuntimeSnapshot:
    account_id: str
    health: AccountHealth = AccountHealth.NORMAL
    enabled: bool = True
    messages_today: int = 0
    daily_message_cap: int = 80
    messages_this_session: int = 0
    session_message_cap: int = 20
    room_enter_count: int = 0
    already_following_anchor: bool = False
    seconds_since_own_last_message: float = 1e9
    seconds_since_last_message_global: float = 1e9
    active_room_id: str | None = None


@dataclass
class LiveRoomRuntimeSnapshot:
    room_id: str
    demand_score: float = 0.0
    danmu_density_metric: float = 0.0
    comment_rate_5m: float = 0.0
    like_rate_5m: float = 0.0
    online_users: int = 0
    anchor_asked_like: bool = False
    anchor_asked_follow: bool = False
    anchor_asked_share: bool = False


@dataclass
class BehaviorAContext:
    room: LiveRoomRuntimeSnapshot
    account: AccountRuntimeSnapshot
    game_label: str = "棋牌"
    recent_danmu_texts: list[str] = field(default_factory=list)
