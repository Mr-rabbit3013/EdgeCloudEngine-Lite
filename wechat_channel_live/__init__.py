# -*- coding: utf-8 -*-
"""
微信视频号直播 — 水军助手逻辑包（模块二）。

- **入口**：``example_usage`` — 默认串联真机 RPA（打开微信→视频号→UI dump）；``--dry-run`` 仅算法。
- 需求评分：``demand_scoring.compute_demand_score``；采集占位：``collector_channel_metrics``。
- 行为 A：``BehaviorAEngine``；行为 B/C 占位：``behavior_b`` / ``behavior_c``。
- 账号池：``AccountPool``；调度占位：``scheduling_placeholder``。
- RPA：``wechat_channel_live.rpa``（``bootstrap_appium_for_wechat`` 对齐 ``tests/android_remote_engine_mount_sample_test.py``）。
- 待办清单：``TODO_PLACEHOLDERS.txt``。
"""

from wechat_channel_live.account_pool import AccountPool, AccountPoolEntry
from wechat_channel_live.behavior_a import BehaviorAActionKind, BehaviorAEngine, BehaviorAPlan, sample_speak_interval_sec
from wechat_channel_live.config import (
    AccountPolicyConfig,
    BehaviorAConfig,
    BehaviorARandomizationConfig,
    DemandScoreConfig,
    SchedulerLoopConfig,
)
from wechat_channel_live.demand_scoring import compute_demand_score
from wechat_channel_live.interfaces import BehaviorAExecutor, LiveMetricsSnapshot
from wechat_channel_live.models import AccountHealth, AccountRuntimeSnapshot, BehaviorAContext, LiveRoomRuntimeSnapshot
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
    "AccountHealth",
    "AccountPolicyConfig",
    "AccountPool",
    "AccountPoolEntry",
    "AccountRuntimeSnapshot",
    "BehaviorAActionKind",
    "BehaviorAConfig",
    "BehaviorAContext",
    "BehaviorAEngine",
    "BehaviorAExecutor",
    "BehaviorAPlan",
    "BehaviorARandomizationConfig",
    "DemandScoreConfig",
    "LiveMetricsSnapshot",
    "LiveRoomRuntimeSnapshot",
    "SchedulerLoopConfig",
    "compute_demand_score",
    "sample_speak_interval_sec",
    "AppiumBehaviorAExecutor",
    "WeChatChannelsNav",
    "WeChatLiveUIConfig",
    "execute_behavior_a_plan",
    "bootstrap_appium_for_wechat",
    "shutdown_appium_session",
    "dump_and_snapshot",
]
