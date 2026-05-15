# -*- coding: utf-8 -*-
"""
微信视频号直播 — 水军助手逻辑包（模块二）。

- **入口**：``example_usage`` — 默认串联真机 RPA（打开微信→视频号→UI dump）；``--dry-run`` 仅算法。
- 需求评分：``demand_scoring.compute_demand_score``；采集占位：``collector_channel_metrics``。
- 行为 A：``BehaviorAEngine``；行为 B/C 占位：``behavior_b`` / ``behavior_c``。
- 调度决策（2.2）：``scheduling_engine.run_scheduling_cycle``；执行层：``scheduler_executor.SchedulerExecutor``；占位兼容：``scheduling_placeholder``。
- RPA：``wechat_channel_live.rpa``（``bootstrap_appium_for_wechat`` 对齐 ``tests/android_remote_engine_mount_sample_test.py``）。
- 待办清单：``TODO_PLACEHOLDERS.txt``。
"""

from wechat_channel_live.account_pool import AccountPool, AccountPoolEntry
from wechat_channel_live.behavior_a import BehaviorAActionKind, BehaviorAEngine, BehaviorAExecuteResult, BehaviorAPlan, sample_speak_interval_sec
from wechat_channel_live.config import (
    AccountPolicyConfig,
    BehaviorAConfig,
    BehaviorARandomizationConfig,
    DemandScoreConfig,
    SchedulerLoopConfig,
)
from wechat_channel_live.demand_scoring import compute_demand_score
from wechat_channel_live.interfaces import BehaviorAExecutor, IAccountPool, LiveMetricsSnapshot
from wechat_channel_live.models import (
    Account,
    AccountHealth,
    AccountRuntimeSnapshot,
    BehaviorAContext,
    LiveRoom,
    LiveRoomRuntimeSnapshot,
    SchedulerAssignment,
)
from wechat_channel_live.scheduling_engine import (
    LiveRoomSchedulingInput,
    SchedulingCycleResult,
    compute_abnormal_account_ratio,
    run_scheduling_cycle,
    wait_for_assignable_accounts,
)
from wechat_channel_live.scheduler_executor import SchedulerExecutor, SchedulerExecutorConfig
from wechat_channel_live.rpa import (
    AppiumBehaviorAExecutor,
    WeChatChannelsNav,
    WeChatLiveUIConfig,
    bootstrap_appium_for_wechat,
    dump_and_snapshot,
    execute_behavior_a_plan,
    shutdown_appium_session,
)

__all__ = [
    "Account",
    "AccountHealth",
    "AccountPolicyConfig",
    "AccountPool",
    "AccountPoolEntry",
    "AccountRuntimeSnapshot",
    "BehaviorAActionKind",
    "BehaviorAConfig",
    "BehaviorAContext",
    "BehaviorAEngine",
    "BehaviorAExecuteResult",
    "BehaviorAExecutor",
    "BehaviorAPlan",
    "BehaviorARandomizationConfig",
    "DemandScoreConfig",
    "IAccountPool",
    "LiveRoomSchedulingInput",
    "LiveMetricsSnapshot",
    "LiveRoom",
    "LiveRoomRuntimeSnapshot",
    "SchedulerAssignment",
    "SchedulerExecutor",
    "SchedulerExecutorConfig",
    "SchedulingCycleResult",
    "SchedulerLoopConfig",
    "compute_abnormal_account_ratio",
    "compute_demand_score",
    "run_scheduling_cycle",
    "wait_for_assignable_accounts",
    "sample_speak_interval_sec",
    "AppiumBehaviorAExecutor",
    "WeChatChannelsNav",
    "WeChatLiveUIConfig",
    "execute_behavior_a_plan",
    "bootstrap_appium_for_wechat",
    "shutdown_appium_session",
    "dump_and_snapshot",
]
