"""调度执行器：将调度结果转换为实际的 RPA 操作。

调度系统返回分配结果后，此模块负责：
1. 账号进场（进入直播间）
2. 账号退场（离开直播间）
3. 账号状态更新
"""

import random
import time
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

from models import Account, LiveRoom, SchedulerAssignment
from interfaces import IAccountPool, IScheduler
from rpa.wechat_channels_nav import WeChatChannelsNav
from rpa.wechat_live_ui_config import WeChatLiveUIConfig
from behavior_a import BehaviorAEngine, BehaviorAConfig


# ==================== 调度执行配置 ====================

@dataclass
class SchedulerExecutorConfig:
    """调度执行器配置。"""

    # 进场延迟（秒）
    entry_delay_min: float = 0.0
    entry_delay_max: float = 120.0

    # 进场后首次发言延迟（秒）
    first_post_delay_min: float = 0.0
    first_post_delay_max: float = 60.0

    # 在场时长上限（分钟）
    max_session_duration_min: int = 30

    # 单场发言数上限
    max_posts_per_session: int = 5

    # 退出冷却时间（分钟）
    exit_cooldown_min: int = 10

    # 直播间同时活跃账号数上限
    max_accounts_per_room: int = 2


# ==================== 调度执行器 ====================

class SchedulerExecutor:
    """调度执行器。

    将调度系统的分配结果转换为实际的 RPA 操作。
    """

    def __init__(
        self,
        account_pool: IAccountPool,
        ui_config: WeChatLiveUIConfig,
        config: Optional[SchedulerExecutorConfig] = None
    ) -> None:
        """初始化调度执行器。

        Args:
            account_pool: 账号池接口
            ui_config: UI 配置对象
            config: 执行器配置
        """
        self.account_pool = account_pool
        self.ui_config = ui_config
        self.config = config or SchedulerExecutorConfig()

        # 运行中的会话追踪
        self._active_sessions: Dict[str, dict] = {}  # account_id -> session_info

    # ==================== 进场执行 ====================

    def execute_entry(
        self,
        assignment: SchedulerAssignment,
        nav: WeChatChannelsNav,
        behavior_a: BehaviorAEngine
    ) -> bool:
        """执行账号进场。

        Args:
            assignment: 调度分配结果
            nav: 导航器（已打开直播间）
            behavior_a: 行为A 引擎

        Returns:
            True 表示进场成功，False 表示失败
        """
        account = assignment.account
        room = assignment.room

        # 更新账号状态
        self.account_pool.update_account_status(
            account.id,
            status="在场中",
            current_room=room.name
        )

        # 随机进场延迟（错峰进入）
        entry_delay = random.uniform(
            self.config.entry_delay_min,
            self.config.entry_delay_max
        )
        print(f"[Executor] 账号 {account.nickname} 进场延迟 {entry_delay:.1f}s...")
        time.sleep(entry_delay)

        # 记录会话
        session_id = f"{account.id}_{room.id}_{time.time()}"
        self._active_sessions[account.id] = {
            "session_id": session_id,
            "account": account,
            "room": room,
            "entry_time": time.time(),
            "post_count": 0,
            "behavior_a": behavior_a,
        }

        print(f"[Executor] ✅ 账号 {account.nickname} 进入直播间 {room.name}")
        return True

    # ==================== 退场执行 ====================

    def execute_exit(self, account_id: str, reason: str = "正常退出") -> bool:
        """执行账号退场。

        Args:
            account_id: 账号 ID
            reason: 退场原因

        Returns:
            True 表示退场成功，False 表示失败
        """
        if account_id not in self._active_sessions:
            print(f"[Executor] ⚠️ 账号 {account_id} 无活跃会话")
            return False

        session = self._active_sessions[account_id]
        account = session["account"]
        room = session["room"]

        # 随机退场延迟（错峰退出）
        exit_delay = random.uniform(0, 60)
        print(f"[Executor] 账号 {account.nickname} 退场延迟 {exit_delay:.1f}s...")
        time.sleep(exit_delay)

        # 更新账号状态
        self.account_pool.update_account_status(
            account.id,
            status="冷却中",
            current_room=None,
            cooldown_until=time.time() + self.config.exit_cooldown_min * 60
        )

        # 清除会话
        del self._active_sessions[account_id]

        print(f"[Executor] ✅ 账号 {account.nickname} 退出直播间 {room.name} ({reason})")
        return True

    # ==================== 会话管理 ====================

    def check_sessions(self) -> List[Tuple[str, str]]:
        """检查所有活跃会话，返回需要退场的账号。

        Returns:
            需要退场的账号列表 [(account_id, reason), ...]
        """
        to_exit: List[Tuple[str, str]] = []

        for account_id, session in list(self._active_sessions.items()):
            # 检查在场时长
            duration = time.time() - session["entry_time"]
            max_duration = self.config.max_session_duration_min * 60
            if duration > max_duration:
                to_exit.append((account_id, f"在场时长超过上限: {duration/60:.1f}min"))
                continue

            # 检查发言数
            if session["post_count"] >= self.config.max_posts_per_session:
                to_exit.append((account_id, f"发言数达到上限: {session['post_count']}"))

        return to_exit

    def execute_behavior_for_session(
        self,
        account_id: str,
        demand_score: float,
        participation_prob: float
    ) -> bool:
        """为指定会话执行行为A。

        Args:
            account_id: 账号 ID
            demand_score: 需求评分
            participation_prob: 参与概率

        Returns:
            True 表示执行成功，False 表示失败
        """
        if account_id not in self._active_sessions:
            return False

        session = self._active_sessions[account_id]
        behavior_a = session["behavior_a"]
        account = session["account"]
        room = session["room"]

        # 执行行为A
        result = behavior_a.execute(
            account=account,
            room=room,
            demand_score=demand_score,
            participation_prob=participation_prob
        )

        if result.success and result.action_type != BehaviorAType.NONE:
            session["post_count"] += 1

        return result.success

    # ==================== 清理 ====================

    def shutdown_all(self) -> None:
        """关闭所有活跃会话。"""
        for account_id in list(self._active_sessions.keys()):
            self.execute_exit(account_id, reason="系统关闭")

        print("[Executor] 所有会话已关闭")
