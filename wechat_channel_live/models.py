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
    # 展示名；空字符串时调度层可用 account_id 作为昵称
    display_nickname: str = ""
    # 导入账号池时的备注与导入时间（ISO 8601 本地时间字符串）
    remark: str = ""
    imported_at: str = ""
    health: AccountHealth = AccountHealth.NORMAL
    enabled: bool = True
    messages_today: int = 0
    daily_message_cap: int = 80
    messages_this_session: int = 0
    session_message_cap: int = 5
    max_presence_minutes: int = 30
    room_enter_count: int = 0
    already_following_anchor: bool = False
    seconds_since_own_last_message: float = 1e9
    seconds_since_last_message_global: float = 1e9
    active_room_id: str | None = None
    session_entered_at: float | None = None
    session_demand_score_at_entry: float = 0.0
    # 进场时采样的实际在场目标（秒）= 配置上限 × [60%, 100%]
    session_presence_target_sec: float | None = None
    # 计划退场：触发条件满足后写入，到达时刻再真正退出并冷却
    pending_exit_at: float | None = None
    pending_exit_reason: str | None = None
    last_exit_at: float | None = None
    # 最近一次本账号成功发出内容后的 time.monotonic()（0 表示尚未记录）
    last_own_message_monotonic: float = 0.0
    # 最近一次成功发言的墙钟时间（ISO 8601 本地时间字符串，空表示尚未发言）
    last_message_at: str = ""
    # 调度执行器（scheduler_executor）写入的辅助字段
    executor_status: str | None = None
    executor_cooldown_until: float | None = None


@dataclass
class Account:
    """调度层使用的账号摘要（与 ``AccountRuntimeSnapshot`` 区分）。"""

    id: str
    nickname: str


@dataclass
class LiveRoom:
    """调度层使用的直播间摘要。"""

    id: str
    name: str


@dataclass
class SchedulerAssignment:
    """一次调度分配：账号 → 直播间（含分配时需求分与互动参与概率）。"""

    account: Account
    room: LiveRoom
    room_demand_score: float = 0.0
    participation_prob: float = 0.35
    # True：账号已在目标直播间，RPA 仅需发弹幕无需重新进房
    continuation: bool = False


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
