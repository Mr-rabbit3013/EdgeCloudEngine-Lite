"""调度执行层：Step4 进场 / Step5 退场与账号状态（配合 ``scheduling_engine`` 决策结果）。"""

from __future__ import annotations

import logging
import random
import time
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

from wechat_channel_live.behavior_a import BehaviorAActionKind, BehaviorAEngine
from wechat_channel_live.config import AccountPolicyConfig
from wechat_channel_live.interfaces import IAccountPool
from wechat_channel_live.models import SchedulerAssignment
from wechat_channel_live.rpa.wechat_channels_nav import WeChatChannelsNav
from wechat_channel_live.rpa.wechat_live_ui_config import WeChatLiveUIConfig

logger = logging.getLogger(__name__)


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


class SchedulerExecutor:
    """将调度分配结果落实为进场/退场节奏与账号池状态更新。"""

    def __init__(
        self,
        account_pool: IAccountPool,
        ui_config: WeChatLiveUIConfig,
        config: Optional[SchedulerExecutorConfig] = None,
        account_policy: Optional[AccountPolicyConfig] = None,
    ) -> None:
        self.account_pool = account_pool
        self.ui_config = ui_config
        self.config = config or SchedulerExecutorConfig()
        self.account_policy = account_policy
        self._active_sessions: Dict[str, dict] = {}

    def execute_entry(
        self,
        assignment: SchedulerAssignment,
        _nav: WeChatChannelsNav,
        behavior_a: BehaviorAEngine,
    ) -> bool:
        account = assignment.account
        room = assignment.room

        self.account_pool.update_account_status(
            account.id,
            status="在场中",
            current_room=room.id,
        )
        self.account_pool.reset_messages_this_session(account.id)

        entry_delay = random.uniform(self.config.entry_delay_min, self.config.entry_delay_max)
        logger.info("[Executor] 账号 %s 进场延迟 %.1fs", account.nickname, entry_delay)
        time.sleep(entry_delay)

        session_id = f"{account.id}_{room.id}_{time.time()}"
        self._active_sessions[account.id] = {
            "session_id": session_id,
            "account": account,
            "room": room,
            "entry_time": time.time(),
            "post_count": 0,
            "behavior_a": behavior_a,
            "demand_score_at_entry": assignment.room_demand_score,
            "participation_prob": assignment.participation_prob,
        }

        observe = random.uniform(self.config.first_post_delay_min, self.config.first_post_delay_max)
        logger.info("[Executor] 账号 %s 进场后观察等待 %.1fs", account.nickname, observe)
        time.sleep(observe)

        logger.info("[Executor] 账号 %s 进入直播间 %s", account.nickname, room.name)
        return True

    def execute_exit(self, account_id: str, reason: str = "正常退出") -> bool:
        if account_id not in self._active_sessions:
            logger.warning("[Executor] 账号 %s 无活跃会话", account_id)
            return False

        session = self._active_sessions[account_id]
        account = session["account"]
        room = session["room"]

        exit_delay = random.uniform(self.config.exit_delay_min, self.config.exit_delay_max)
        logger.info("[Executor] 账号 %s 退场延迟 %.1fs", account.nickname, exit_delay)
        time.sleep(exit_delay)

        self.account_pool.update_account_status(
            account.id,
            status="冷却中",
            current_room=None,
            cooldown_until=time.time() + self.config.exit_cooldown_min * 60,
        )

        del self._active_sessions[account_id]

        logger.info("[Executor] 账号 %s 退出直播间 %s (%s)", account.nickname, room.name, reason)
        return True

    def check_sessions(
        self,
        room_demand_scores: Optional[Dict[str, float]] = None,
    ) -> List[Tuple[str, str]]:
        """Step5：在场时长、单场发言上限、需求评分显著回落 → 建议退场。"""
        to_exit: List[Tuple[str, str]] = []
        for account_id, session in list(self._active_sessions.items()):
            duration = time.time() - session["entry_time"]
            max_duration = self.config.max_session_duration_min * 60
            if duration > max_duration:
                to_exit.append((account_id, f"在场时长超过上限: {duration/60:.1f}min"))
                continue

            if session["post_count"] >= self.config.max_posts_per_session:
                to_exit.append((account_id, f"发言数达到上限: {session['post_count']}"))
                continue

            room = session["room"]
            if room_demand_scores is not None:
                latest = room_demand_scores.get(room.id)
                if latest is not None:
                    at_entry = float(session.get("demand_score_at_entry", 0.0))
                    if at_entry > 0 and latest < at_entry - self.config.demand_score_recycle_delta:
                        to_exit.append(
                            (
                                account_id,
                                f"直播间需求评分回落回收: {latest:.1f} < {at_entry:.1f} - {self.config.demand_score_recycle_delta}",
                            )
                        )
                        continue

        return to_exit

    def execute_behavior_for_session(
        self,
        account_id: str,
        demand_score: float,
        participation_prob: Optional[float] = None,
    ) -> bool:
        if account_id not in self._active_sessions:
            return False

        session = self._active_sessions[account_id]
        behavior_a = session["behavior_a"]
        account = session["account"]
        room = session["room"]
        p = participation_prob if participation_prob is not None else float(session.get("participation_prob", 0.35))

        if self.account_policy is not None:
            snap = self.account_pool.get_runtime_snapshot(account_id)
            if snap is not None and snap.last_own_message_monotonic > 0:
                min_gap_sec = self.account_policy.min_gap_between_messages_minutes * 60.0
                if min_gap_sec > 0 and (time.monotonic() - snap.last_own_message_monotonic) < min_gap_sec:
                    return False

        result = behavior_a.execute(
            account=account,
            room=room,
            demand_score=demand_score,
            participation_prob=p,
        )

        if result.success and result.action_type != BehaviorAActionKind.NONE:
            session["post_count"] += 1
            if result.action_type == BehaviorAActionKind.TEXT_COMMENT:
                self.account_pool.record_message_sent(account_id)

        return result.success

    def shutdown_all(self) -> None:
        for account_id in list(self._active_sessions.keys()):
            self.execute_exit(account_id, reason="系统关闭")

        logger.info("[Executor] 所有会话已关闭")
