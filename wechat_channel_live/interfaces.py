# -*- coding: utf-8 -*-
"""与采集层、RPA 执行层对接的协议。"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, List, Optional, Protocol, runtime_checkable

if TYPE_CHECKING:
    from wechat_channel_live.account_pool import AccountPoolEntry
    from wechat_channel_live.models import AccountRuntimeSnapshot


@dataclass
class LiveMetricsSnapshot:
    """视频号助手数据大屏近 5min 趋势（P0 + 可选 P1）。"""

    room_id: str
    avg_online_users: float = 0.0  # auto_live：Redis data.onlineWatchUv（在线得分与评论/点赞率分母）
    comments_5m: int = 0
    likes_5m: int = 0
    comment_rate: float = 0.0  # 兼容字段；评论得分请用 comment_user_rate
    comment_user_rate: float = 0.0  # auto_live：Redis data.percentages.comment_user_rate
    like_rate: float = 0.0  # 兼容字段；点赞得分请用 like_user_rate
    like_user_rate: float = 0.0  # auto_live：Redis data.percentages.like_user_rate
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


@runtime_checkable
class IAccountPool(Protocol):
    """账号池：供调度决策与执行层更新状态。"""

    def available_for_assign(self) -> List["AccountPoolEntry"]:
        """Step2：返回当前可分配账号条目（正常、未达日上限、未在播、未在冷却）。"""
        ...

    def update_account_status(
        self,
        account_id: str,
        *,
        status: str,
        current_room: Optional[str] = None,
        cooldown_until: Optional[float] = None,
    ) -> None:
        ...

    def reset_messages_this_session(self, account_id: str) -> None:
        """进入新一场直播间前将单场发言计数清零。"""
        ...

    def record_message_sent(self, account_id: str) -> None:
        """单场 / 日发言计数与最小发言间隔时间戳（执行层在成功发言后调用）。"""
        ...

    def get_runtime_snapshot(self, account_id: str) -> Optional["AccountRuntimeSnapshot"]:
        ...
