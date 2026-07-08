"""调度执行层配置（Step4/5 参数；退场调度见 exit_scheduler / device_runner）。"""

from __future__ import annotations

from dataclasses import dataclass

from wechat_channel_live.config import AccountPolicyConfig


@dataclass
class SchedulerExecutorConfig:
    """Step4/5 执行层参数（默认值与 ``AccountPolicyConfig`` 建议对齐）。"""

    entry_delay_min: float = 0.0
    entry_delay_max: float = 120.0
    first_post_delay_min: float = 0.0
    first_post_delay_max: float = 60.0
    max_session_duration_min: int = 30
    max_posts_per_session: int = 5
    exit_cooldown_min: int = 10
    max_accounts_per_room: int = 2
    exit_delay_min: float = 0.0
    exit_delay_max: float = 60.0
    """当前直播间需求评分较分配时刻下降超过该差值时，回收账号（Step5）。"""
    demand_score_recycle_delta: float = 15.0

    @classmethod
    def from_account_policy(cls, p: AccountPolicyConfig) -> SchedulerExecutorConfig:
        """用账号策略一键填充执行层时长/场次/冷却等字段。"""
        return cls(
            max_session_duration_min=p.max_presence_minutes,
            max_posts_per_session=p.max_messages_per_session,
            exit_cooldown_min=p.cooldown_after_exit_minutes,
        )
