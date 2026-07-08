# -*- coding: utf-8 -*-
"""
微信视频号直播 — 水军助手逻辑包（模块二）。

- **入口**：``main`` / ``python -m wechat_channel_live`` — Redis 监测 + 调度 + 可选真机 RPA。
- 配置：唯一文件 ``scheduling_config.json``；``scheduling_config.load_scheduling_config``。
- 需求评分：``demand_scoring.compute_demand_score``；采集：``collector_auto_live_redis``。
- 行为 A：``BehaviorAEngine``；调度决策：``scheduling_engine.run_scheduling_cycle``。
- RPA：``wechat_channel_live.rpa``。
"""

from wechat_channel_live.account_pool import AccountPool, AccountPoolEntry
from wechat_channel_live.behavior_a import BehaviorAActionKind, BehaviorAEngine, BehaviorAExecuteResult, BehaviorAPlan, sample_speak_interval_sec
from wechat_channel_live.collector_auto_live_redis import (
    AutoLiveRoomRecord,
    fetch_live_rooms_from_redis,
    fetch_room_metrics_snapshots,
)
from wechat_channel_live.collector_channel_metrics import fetch_live_metrics, fetch_live_metrics_placeholder
from wechat_channel_live.collector_redis_metrics import fetch_live_metrics_from_redis
from wechat_channel_live.config import (
    AccountPolicyConfig,
    AutoLiveRedisConfig,
    BehaviorAConfig,
    BehaviorARandomizationConfig,
    DemandScoreConfig,
    RedisMetricsConfig,
    SchedulerLoopConfig,
)
from wechat_channel_live.demand_scoring import compute_demand_score
from wechat_channel_live.live_comment import (
    LiveCommentRequest,
    LiveCommentResult,
    LiveCommentScene,
    resolve_live_comment,
    scene_to_water_behavior,
    set_live_comment_resolver,
)
from wechat_channel_live.water_reply import (
    WaterBehaviorType,
    build_water_reply_request,
    call_water_reply_api,
    resolve_water_reply_text,
)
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
from wechat_channel_live.scheduling_config import (
    AccountConfig,
    CONFIG_FILE_PATH,
    DeviceConfig,
    RoomConfig,
    SchedulingConfig,
    apply_wechat_ui_overrides,
    build_wechat_live_ui,
    device_for_account,
    load_scheduling_config,
    require_devices,
    resolve_device_serial,
    resolve_send_initial_message,
)
from wechat_channel_live.scheduler_runner import (
    run_scheduler_loop,
    run_scheduling_core,
)
from wechat_channel_live.scheduler_executor import SchedulerExecutorConfig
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
    "AccountConfig",
    "AccountPolicyConfig",
    "DeviceConfig",
    "RoomConfig",
    "SchedulingConfig",
    "CONFIG_FILE_PATH",
    "device_for_account",
    "require_devices",
    "resolve_device_serial",
    "apply_wechat_ui_overrides",
    "build_wechat_live_ui",
    "resolve_send_initial_message",
    "LiveCommentScene",
    "LiveCommentRequest",
    "LiveCommentResult",
    "resolve_live_comment",
    "set_live_comment_resolver",
    "scene_to_water_behavior",
    "WaterBehaviorType",
    "build_water_reply_request",
    "call_water_reply_api",
    "resolve_water_reply_text",
    "run_scheduler_loop",
    "run_scheduling_core",
    "AccountHealth",
    "AutoLiveRedisConfig",
    "AutoLiveRoomRecord",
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
    "RedisMetricsConfig",
    "fetch_live_metrics",
    "fetch_live_metrics_placeholder",
    "fetch_live_metrics_from_redis",
    "fetch_live_rooms_from_redis",
    "fetch_room_metrics_snapshots",
    "IAccountPool",
    "LiveRoomSchedulingInput",
    "LiveMetricsSnapshot",
    "LiveRoom",
    "LiveRoomRuntimeSnapshot",
    "SchedulerAssignment",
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
