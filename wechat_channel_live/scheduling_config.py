# -*- coding: utf-8 -*-
"""调度服务 JSON 配置加载与数据结构。"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field, replace
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

_MODULE_DIR = Path(__file__).resolve().parent
_REPO_ROOT = _MODULE_DIR.parent

# 项目唯一运行时配置文件（devices / accounts / redis / wechat_ui 均在此）
CONFIG_FILE_PATH = _MODULE_DIR / "scheduling_config.json"


@dataclass
class RoomConfig:
    """单个直播间的调度覆盖配置（可选，默认从 Redis 发现）。"""

    id: str
    name: str
    target_active_accounts: int = 2
    current_active_accounts: int = 0
    metrics: Dict[str, Any] = field(default_factory=dict)


@dataclass
class AccountConfig:
    """账号池中的单个账号初始状态。"""

    account_id: str
    display_nickname: str = ""
    enabled: bool = True
    remark: str = ""
    imported_at: str = ""
    room_enter_count: int = 0
    already_following_anchor: bool = False
    seconds_since_last_message_global: float = 30.0
    device_id: str = ""
    max_messages_per_day: Optional[int] = None
    max_messages_per_session: Optional[int] = None
    max_presence_minutes: Optional[int] = None
    # main=主微信，clone=微信分身（系统双开 / 独立包名）
    wechat_identity: str = "main"
    wechat_android_user: Optional[int] = None
    wechat_package: str = ""


@dataclass
class DeviceConfig:
    """Android 真机设备及其绑定的账号。"""

    device_id: str
    account_ids: List[str] = field(default_factory=list)
    wechat_ui: Dict[str, Any] = field(default_factory=dict)
    enabled: bool = True
    appium_host: str = ""
    appium_port: Optional[int] = None
    system_port: Optional[int] = None
    appium_caps: Dict[str, Any] = field(default_factory=dict)


@dataclass
class RpaConcurrencyConfig:
    """真机 RPA 运行时策略（``scheduling_config.json`` → ``rpa`` 段）。"""

    concurrent_devices: bool = False
    max_concurrent_devices: int = 0
    multi_room_per_device: bool = True
    max_rooms_per_device_per_cycle: int = 0
    device_startup_stagger_sec: float = 2.0
    concurrent_min_stagger_sec: float = 15.0
    # 进房后是否发言（文案由 live_comment.resolve_live_comment 生成，不在此配置）
    send_initial_message_on_enter: bool = False
    # 方案 D：多设备时各用独立 Appium Server 端口（appium_base_port + 设备序号）
    dual_appium_server: bool = True
    appium_base_port: int = 4723
    # 并发子进程启动前，主进程串行预建会话（安装 Settings / uiautomator2，避免双机同时撞 5s 超时）
    serial_session_bootstrap: bool = True
    session_bootstrap_interval_sec: float = 15.0
    # 合并进 desired_caps，缓解「Appium Settings app is not running after 5000ms」
    appium_session_caps: Dict[str, Any] = field(default_factory=dict)


@dataclass
class SchedulingConfig:
    """调度服务完整配置。"""

    devices: List[DeviceConfig] = field(default_factory=list)
    wechat_ui: Dict[str, Any] = field(default_factory=dict)
    rooms: List[RoomConfig] = field(default_factory=list)
    accounts: List[AccountConfig] = field(default_factory=list)
    metrics_source: str = "auto_live"
    redis: Dict[str, Any] = field(default_factory=dict)
    auto_live: Dict[str, Any] = field(default_factory=dict)
    # 单直播间同时活跃水军上限 M（文档中的 M）
    max_accounts_per_room: int = 2
    scheduler: Dict[str, Any] = field(default_factory=dict)
    demand_score: Dict[str, Any] = field(default_factory=dict)
    scheduling_strategy: Dict[str, Any] = field(default_factory=dict)
    participation_probability: Dict[str, Any] = field(default_factory=dict)
    rpa: Dict[str, Any] = field(default_factory=dict)
    account_policy: Dict[str, Any] = field(default_factory=dict)
    behavior_a: Dict[str, Any] = field(default_factory=dict)
    behavior_b: Dict[str, Any] = field(default_factory=dict)
    behavior_c: Dict[str, Any] = field(default_factory=dict)
    timeline: Dict[str, Any] = field(default_factory=dict)


def resolve_timeline_layout(cfg: SchedulingConfig) -> str:
    """``timeline.layout``：``vertical`` | ``horizontal`` | ``gantt``。"""
    raw = str((cfg.timeline or {}).get("layout") or "vertical").strip().lower()
    if raw in ("horizontal", "h", "24h"):
        return "horizontal"
    if raw in ("gantt", "g", "feishu"):
        return "gantt"
    return "vertical"


def _resolve_max_accounts_per_room(raw: Dict[str, Any], scheduler_raw: Dict[str, Any]) -> int:
    """解析 M：单直播间同时活跃水军上限。支持 ``max_accounts_per_room`` / ``M`` / 旧字段 ``default_target_active_accounts``。"""
    for source in (raw, scheduler_raw):
        for key in ("max_accounts_per_room", "M"):
            if source.get(key) is not None:
                return max(0, int(source[key]))
    legacy = raw.get("default_target_active_accounts")
    if legacy is not None:
        return max(0, int(legacy))
    return 2


def build_scheduler_executor_config(cfg: SchedulingConfig) -> Any:
    """从 ``SchedulingConfig`` 构建 ``SchedulerExecutorConfig``（含 M 与账号策略）。"""
    from dataclasses import replace

    from wechat_channel_live.scheduler_executor import SchedulerExecutorConfig

    policy = build_account_policy_config(cfg)
    base = SchedulerExecutorConfig.from_account_policy(policy)
    return replace(
        base,
        max_accounts_per_room=cfg.max_accounts_per_room,
        exit_delay_min=float(policy.exit_delay_sec_min),
        exit_delay_max=float(policy.exit_delay_sec_max),
        demand_score_recycle_delta=policy.demand_score_recycle_delta,
    )


def build_account_policy_config(cfg: SchedulingConfig) -> Any:
    """从 ``SchedulingConfig.account_policy`` 解析账号策略。"""
    from wechat_channel_live.config import parse_account_policy_config

    return parse_account_policy_config(cfg.account_policy or None)


def build_behavior_a_config(cfg: SchedulingConfig) -> Any:
    """构建行为 A 配置，发言最小间隔与账号策略对齐。"""
    from wechat_channel_live.config import BehaviorAConfig, BehaviorARandomizationConfig

    policy = build_account_policy_config(cfg)
    raw = cfg.behavior_a or {}
    rand_raw = raw.get("randomization") if isinstance(raw.get("randomization"), dict) else {}
    randomization = BehaviorARandomizationConfig(
        enter_delay_sec_min=int(rand_raw.get("enter_delay_sec_min", 0)),
        enter_delay_sec_max=int(rand_raw.get("enter_delay_sec_max", 120)),
        first_speak_after_enter_sec_min=int(
            rand_raw.get("first_speak_after_enter_sec_min", 0)
        ),
        first_speak_after_enter_sec_max=int(
            rand_raw.get("first_speak_after_enter_sec_max", 60)
        ),
        speak_interval_sec_min_factor=float(
            rand_raw.get("speak_interval_sec_min_factor", 1.0)
        ),
        speak_interval_sec_max_factor=float(
            rand_raw.get("speak_interval_sec_max_factor", 3.0)
        ),
        exit_delay_sec_min=int(rand_raw.get("exit_delay_sec_min", 0)),
        exit_delay_sec_max=int(rand_raw.get("exit_delay_sec_max", 60)),
    )
    return BehaviorAConfig(
        min_demand_score_to_act=float(raw.get("min_demand_score_to_act", 0.0)),
        danmu_density_threshold=float(raw.get("danmu_density_threshold", 0.0)),
        min_interval_between_messages_sec=policy.min_gap_between_messages_minutes * 60.0,
        randomization=randomization,
    )


def build_behavior_b_config(cfg: SchedulingConfig) -> Any:
    """构建行为 B 配置，发言最小间隔与账号策略对齐。"""
    from wechat_channel_live.config import parse_behavior_b_config

    policy = build_account_policy_config(cfg)
    raw = dict(cfg.behavior_b or {})
    if raw.get("min_interval_between_messages_sec") is None:
        raw["min_interval_between_messages_sec"] = policy.min_gap_between_messages_minutes * 60.0
    return parse_behavior_b_config(raw)


def build_behavior_c_config(cfg: SchedulingConfig) -> Any:
    """构建行为 C 配置，发言最小间隔与账号策略对齐。"""
    from wechat_channel_live.config import parse_behavior_c_config

    policy = build_account_policy_config(cfg)
    raw = dict(cfg.behavior_c or {})
    if raw.get("min_interval_between_messages_sec") is None:
        raw["min_interval_between_messages_sec"] = policy.min_gap_between_messages_minutes * 60.0
    return parse_behavior_c_config(raw)


def default_appium_session_caps() -> Dict[str, Any]:
    """UiAutomator2 建会话默认超时（毫秒），可通过 ``rpa.appium_session_caps`` 覆盖。"""
    return {
        "uiautomator2ServerInstallTimeout": 120000,
        "adbInstallTimeout": 120000,
        "settingsAppStartupTimeout": 30000,
        "adbSettingsAppLaunchTimeout": 30000,
    }


def build_rpa_concurrency_config(cfg: SchedulingConfig) -> RpaConcurrencyConfig:
    """从 ``SchedulingConfig.rpa`` 解析 RPA 运行时策略。"""
    raw = cfg.rpa or {}
    send_initial = raw.get("send_initial_message_on_enter")
    if send_initial is None:
        legacy = (cfg.wechat_ui or {}).get("send_initial_message_on_enter")
        send_initial = bool(legacy) if legacy is not None else False
    caps_raw = raw.get("appium_session_caps")
    session_caps = default_appium_session_caps()
    if isinstance(caps_raw, dict):
        session_caps.update(caps_raw)
    return RpaConcurrencyConfig(
        concurrent_devices=bool(raw.get("concurrent_devices", False)),
        max_concurrent_devices=max(0, int(raw.get("max_concurrent_devices", 0))),
        multi_room_per_device=bool(raw.get("multi_room_per_device", True)),
        max_rooms_per_device_per_cycle=max(0, int(raw.get("max_rooms_per_device_per_cycle", 0))),
        device_startup_stagger_sec=max(0.0, float(raw.get("device_startup_stagger_sec", 2.0))),
        concurrent_min_stagger_sec=max(0.0, float(raw.get("concurrent_min_stagger_sec", 15.0))),
        send_initial_message_on_enter=bool(send_initial),
        dual_appium_server=bool(raw.get("dual_appium_server", True)),
        appium_base_port=max(1, int(raw.get("appium_base_port", 4723))),
        serial_session_bootstrap=bool(raw.get("serial_session_bootstrap", True)),
        session_bootstrap_interval_sec=max(
            0.0, float(raw.get("session_bootstrap_interval_sec", 15.0))
        ),
        appium_session_caps=session_caps,
    )


def resolve_device_appium_port(
    device: DeviceConfig,
    index: int,
    rpa_cfg: RpaConcurrencyConfig,
    *,
    concurrent: bool,
) -> int:
    """解析设备 Appium 端口：显式配置优先；并发且 dual_appium_server 时 base_port + index。"""
    if device.appium_port is not None:
        return int(device.appium_port)
    env_port = os.environ.get("APPIUM_PORT", "").strip()
    if env_port and not concurrent:
        return int(env_port)
    if concurrent and rpa_cfg.dual_appium_server:
        return int(rpa_cfg.appium_base_port) + int(index)
    return int(rpa_cfg.appium_base_port)


def merge_appium_extra_caps(
    device: DeviceConfig,
    rpa_cfg: Optional[RpaConcurrencyConfig] = None,
) -> Dict[str, Any]:
    """设备 appium_caps + 全局 rpa.appium_session_caps。"""
    merged: Dict[str, Any] = {}
    if rpa_cfg is not None:
        merged.update(dict(rpa_cfg.appium_session_caps or {}))
    merged.update(dict(device.appium_caps or {}))
    return merged


# ---------------------------------------------------------------------------
# wechat_ui / RPA UI：统一从 scheduling_config.json 装配（勿在业务模块散落 merge）
# ---------------------------------------------------------------------------

_WECHAT_UI_META_KEYS = frozenset()


def merge_wechat_ui_raw(
    cfg: SchedulingConfig,
    device: Optional[DeviceConfig] = None,
) -> Dict[str, Any]:
    """合并全局 ``wechat_ui`` 与设备级 ``devices[].wechat_ui``（设备覆盖全局）。"""
    merged = dict(cfg.wechat_ui or {})
    if device is not None and device.wechat_ui:
        merged.update(device.wechat_ui)
    return merged


def wechat_ui_dataclass_overrides(raw: Dict[str, Any]) -> Dict[str, Any]:
    """从合并后的 dict 中取出可映射到 ``WeChatLiveUIConfig`` 的字段（剔除元数据键）。"""
    from dataclasses import fields

    from wechat_channel_live.rpa.wechat_live_ui_config import WeChatLiveUIConfig

    allowed = {f.name for f in fields(WeChatLiveUIConfig)}
    return {
        k: v
        for k, v in raw.items()
        if k in allowed and k not in _WECHAT_UI_META_KEYS
    }


def _normalize_ui_coordinate_value(value: Any) -> Any:
    """将 JSON 中的 ``[x, y]`` 转为 ``(x, y)``。"""
    if isinstance(value, (list, tuple)) and len(value) == 2:
        return (int(value[0]), int(value[1]))
    return value


def apply_wechat_ui_overrides(ui: Any, overrides: Dict[str, Any]) -> Any:
    """将 JSON ``wechat_ui`` 字段覆盖到 ``WeChatLiveUIConfig`` 实例。"""
    from dataclasses import fields, replace

    from wechat_channel_live.rpa.wechat_live_ui_config import UI_COORDINATE_FIELD_NAMES

    field_overrides = wechat_ui_dataclass_overrides(overrides)
    if not field_overrides:
        return ui
    allowed = {f.name for f in fields(ui)}
    kwargs: Dict[str, Any] = {}
    for key, value in field_overrides.items():
        if key not in allowed:
            continue
        if key in UI_COORDINATE_FIELD_NAMES:
            kwargs[key] = _normalize_ui_coordinate_value(value)
        else:
            kwargs[key] = value
    return replace(ui, **kwargs)


def build_wechat_live_ui(
    cfg: SchedulingConfig,
    device: Optional[DeviceConfig] = None,
    *,
    live_room_name: Optional[str] = None,
) -> Any:
    """
    从 ``SchedulingConfig`` 构建 ``WeChatLiveUIConfig``（坐标等 UI 字段；弹幕文案不走此配置）。

    所有 RPA / 冒烟 / 测试脚本应调用此函数，勿自行 ``{**cfg.wechat_ui, **device.wechat_ui}``。
    """
    from wechat_channel_live.rpa.wechat_live_ui_config import WeChatLiveUIConfig

    device_id = (device.device_id if device is not None else "").strip()
    ui = apply_wechat_ui_overrides(
        WeChatLiveUIConfig.for_device(device_id),
        merge_wechat_ui_raw(cfg, device),
    )
    if live_room_name and str(live_room_name).strip():
        return replace(ui, live_room=str(live_room_name).strip())
    return ui


def with_live_room_search(ui: Any, live_room_name: str) -> Any:
    """为单次进房覆盖搜索关键词。"""
    from dataclasses import replace

    name = (live_room_name or "").strip()
    if name:
        return replace(ui, live_room=name)
    return ui


def default_live_room_search(cfg: SchedulingConfig) -> str:
    """``wechat_ui.live_room`` 全局默认搜索词（无分配任务时的兜底）。"""
    return str((cfg.wechat_ui or {}).get("live_room") or "").strip()


def resolve_live_room_search_name(
    assignments: List[Dict[str, Any]],
    cfg: SchedulingConfig,
) -> str:
    """从分配任务中取最高分直播间的 ``room_name``，否则回退 ``wechat_ui.live_room``。"""
    if assignments:
        best = max(assignments, key=lambda a: float(a.get("room_demand_score", 0.0)))
        name = (best.get("room_name") or "").strip()
        if name:
            return name
    return default_live_room_search(cfg)


def resolve_send_initial_message(
    cfg: SchedulingConfig,
    *,
    rpa_cfg: Optional[RpaConcurrencyConfig] = None,
    override: Optional[bool] = None,
) -> bool:
    """
    是否进房后发送弹幕（文案由 ``live_comment.resolve_live_comment`` 生成）。

    优先级：显式 ``override``（如 CLI ``--send-message``）> ``rpa.send_initial_message_on_enter``。
    """
    if override is not None:
        return bool(override)
    resolved = rpa_cfg or build_rpa_concurrency_config(cfg)
    return bool(resolved.send_initial_message_on_enter)


def resolve_appium_connect_kwargs(
    device: DeviceConfig,
    *,
    index: int = 0,
    auto_start_server: bool = True,
    check_plugin: bool = False,
    rpa_cfg: Optional[RpaConcurrencyConfig] = None,
    concurrent: bool = False,
) -> Dict[str, Any]:
    """从设备配置 + 环境变量组装 Appium 连接参数（统一入口）。"""
    rpa_cfg = rpa_cfg or RpaConcurrencyConfig()
    host = (device.appium_host or "").strip() or os.environ.get("APPIUM_HOST", "127.0.0.1")
    port = resolve_device_appium_port(device, index, rpa_cfg, concurrent=concurrent)
    system_port = device.system_port if device.system_port is not None else 8200 + index
    return {
        "host": host,
        "port": port,
        "device": device.device_id,
        "system_port": system_port,
        "extra_caps": merge_appium_extra_caps(device, rpa_cfg),
        "auto_start_server": auto_start_server,
        "check_plugin": check_plugin,
    }


def find_device(cfg: SchedulingConfig, device_id: str) -> Optional[DeviceConfig]:
    """按 ``device_id`` 查找设备配置。"""
    return next((d for d in cfg.devices if d.device_id == device_id), None)


def build_redis_metrics_config(cfg: SchedulingConfig) -> Any:
    """从 ``SchedulingConfig.redis`` 解析 ``RedisMetricsConfig``。"""
    from wechat_channel_live.config import RedisMetricsConfig

    raw = cfg.redis or {}
    base = RedisMetricsConfig()
    if not raw:
        return base
    kwargs: Dict[str, Any] = {}
    if "enabled" in raw:
        kwargs["enabled"] = bool(raw["enabled"])
    if raw.get("host"):
        kwargs["host"] = str(raw["host"])
    if raw.get("port") is not None:
        kwargs["port"] = int(raw["port"])
    if raw.get("password") is not None:
        kwargs["password"] = str(raw["password"])
    if raw.get("db") is not None:
        kwargs["db"] = int(raw["db"])
    if raw.get("key_template"):
        kwargs["key_template"] = str(raw["key_template"])
    if raw.get("storage") in ("hash", "json"):
        kwargs["storage"] = str(raw["storage"])
    if raw.get("socket_timeout_sec") is not None:
        kwargs["socket_timeout_sec"] = float(raw["socket_timeout_sec"])
    return replace(base, **kwargs)


def active_devices(cfg: SchedulingConfig) -> List[DeviceConfig]:
    """返回 ``enabled=true`` 且 ``device_id`` 非空的设备列表。"""
    out: List[DeviceConfig] = []
    for dev in cfg.devices:
        if not dev.enabled:
            continue
        if not (dev.device_id or "").strip():
            continue
        out.append(dev)
    return out


def build_scheduler_loop_config(
    cfg: SchedulingConfig,
    *,
    interval_sec: Optional[float] = None,
) -> Any:
    """从 ``SchedulingConfig`` 构建 ``SchedulerLoopConfig``（含 M）。"""
    from wechat_channel_live.config import SchedulerLoopConfig

    sch = cfg.scheduler or {}
    resolved_interval = interval_sec if interval_sec is not None else float(sch.get("interval_sec", 300.0))
    return SchedulerLoopConfig(
        interval_sec=resolved_interval,
        decision_timeout_sec=float(sch.get("decision_timeout_sec", 60.0)),
        max_accounts_per_room=cfg.max_accounts_per_room,
        abnormal_account_ratio_alert_threshold=float(
            sch.get("abnormal_account_ratio_alert_threshold", 0.25)
        ),
    )


def _default_config_raw() -> Dict[str, Any]:
    return {
        "metrics_source": "auto_live",
        "scheduler": {
            "max_accounts_per_room": 2,
            "interval_sec": 300,
            "decision_timeout_sec": 60,
            "abnormal_account_ratio_alert_threshold": 0.25,
        },
        "demand_score": {
            "weight_comment": 0.5,
            "weight_like": 0.3,
            "weight_online": 0.2,
            "C_avg": 0.001,
            "L_avg": 0.001,
            "U_avg": 5,
            "comment_score_bands": [
                {"max_c_avg_ratio": 0.5, "score": 80},
                {"max_c_avg_ratio": 1.0, "score": 50},
                {"max_c_avg_ratio": 2.0, "score": 20},
                {"max_c_avg_ratio": None, "score": 0},
            ],
            "online_score_bands": [
                {"max_u_avg_ratio": 0.3, "score": 100},
                {"max_u_avg_ratio": 0.7, "score": 70},
                {"max_u_avg_ratio": 1.3, "score": 35},
                {"max_u_avg_ratio": 2.0, "score": 10},
                {"max_u_avg_ratio": None, "score": 0},
            ],
            "like_score_bands": [
                {"max_l_avg_ratio": 0.5, "score": 80},
                {"max_l_avg_ratio": 1.0, "score": 50},
                {"max_l_avg_ratio": 2.0, "score": 20},
                {"max_l_avg_ratio": None, "score": 0},
            ],
        },
        "scheduling_strategy": {
            "tiers": [
                {"min_demand_score": 80, "target_accounts": "M", "probability": 0.70},
                {"min_demand_score": 60, "target_accounts": "M", "probability": 0.55},
                {"min_demand_score": 40, "target_accounts": "min_M_1", "probability": 0.40},
                {"min_demand_score": 20, "target_accounts": "min_M_1", "probability": 0.15},
                {"min_demand_score": 0, "target_accounts": "zero", "probability": 0.00},
            ]
        },
        "auto_live": {
            "enabled": True,
            "host": "192.168.105.222",
            "port": 6379,
            "password": "autolive",
            "live_rooms_key": "auto_live:live_rooms",
            "live_metrics_key": "auto_live:live_metrics",
            "event_bus_key_template": "auto_live:bus:events:{live_id}",
            "event_bus_topic_key_template": "auto_live:bus:events:{live_id}:topic",
            "event_bus_comment_key_template": "auto_live:bus:events:{live_id}:comment",
            "water_reply_url": "http://192.168.105.240:8822/api/v1/water/reply",
            "water_reply_timeout_sec": 15,
        },
        "account_policy": {
            "max_presence_minutes": 120,
            "max_messages_per_session": 24,
            "max_messages_per_day": 80,
            "cooldown_after_exit_minutes": 10,
            "min_gap_between_messages_minutes": 1.5,
            "exit_delay_sec_min": 0,
            "exit_delay_sec_max": 60,
            "presence_target_ratio_min": 0.6,
            "presence_target_ratio_max": 1.0,
            "demand_score_recycle_delta": 15,
        },
        "behavior_a": {
            "randomization": {
                "enter_delay_sec_min": 0,
                "enter_delay_sec_max": 120,
                "first_speak_after_enter_sec_min": 0,
                "first_speak_after_enter_sec_max": 60,
            }
        },
        "behavior_b": {
            "enabled": True,
            "observation_window_sec_min": 8,
            "observation_window_sec_max": 15,
            "natural_reply_prob_factor": 0.5,
            "min_host_content_length": 1,
            "randomization": {
                "reply_delay_sec_min": 0,
                "reply_delay_sec_max": 3
            }
        },
        "behavior_c": {
            "enabled": True,
            "min_comment_content_length": 1,
            "randomization": {
                "reply_delay_sec_min": 0,
                "reply_delay_sec_max": 3
            }
        },
        "rpa": {
            "concurrent_devices": False,
            "max_concurrent_devices": 0,
            "multi_room_per_device": True,
            "max_rooms_per_device_per_cycle": 0,
            "device_startup_stagger_sec": 2.0,
            "concurrent_min_stagger_sec": 15.0,
            "send_initial_message_on_enter": False,
            "dual_appium_server": True,
            "appium_base_port": 4723,
            "serial_session_bootstrap": True,
            "session_bootstrap_interval_sec": 15.0,
            "appium_session_caps": default_appium_session_caps(),
        },
        "devices": [
            {
                "device_id": "ADDK6R4B25004242",
                "account_ids": ["wx_001"],
                "enabled": True,
                "system_port": 8200,
            },
            {
                "device_id": "e4acfeba",
                "account_ids": ["wx_002"],
                "enabled": True,
                "system_port": 8201,
            },
        ],
        "wechat_ui": {
            "live_room": "",
        },
        "rooms": [],
        "accounts": [
            {
                "account_id": "wx_001",
                "display_nickname": "南风知我意",
                "enabled": True,
                "remark": "",
                "imported_at": "2026-02-10T00:00:00",
                "room_enter_count": 6,
                "already_following_anchor": False,
                "seconds_since_last_message_global": 30.0,
                "device_id": "ADDK6R4B25004242",
            },
            {
                "account_id": "wx_002",
                "display_nickname": "听风说",
                "enabled": True,
                "remark": "",
                "imported_at": "2026-02-10T00:00:00",
                "room_enter_count": 3,
                "already_following_anchor": False,
                "seconds_since_last_message_global": 45.0,
                "device_id": "e4acfeba",
            },
        ],
    }


def default_wechat_account_id(index: int) -> str:
    """按导入顺序生成平台账号 ID：wx_001、wx_002 …"""
    return f"wx_{index + 1:03d}"


def _parse_imported_at(raw_val: Any) -> str:
    if raw_val is None or raw_val == "":
        return datetime.now().astimezone().replace(microsecond=0).isoformat(timespec="seconds")
    return str(raw_val).strip()


def _parse_accounts(raw: Dict[str, Any]) -> List[AccountConfig]:
    acc_in = raw.get("accounts") or []
    if not isinstance(acc_in, list) or not acc_in:
        raise ValueError("'accounts' must be a non-empty list")
    accounts: List[AccountConfig] = []
    for i, a in enumerate(acc_in):
        if not isinstance(a, dict):
            raise ValueError(f"accounts[{i}] must be an object")
        aid_raw = a.get("account_id")
        aid = str(aid_raw).strip() if aid_raw else default_wechat_account_id(i)
        enabled = a.get("enabled", True)
        if not isinstance(enabled, bool):
            raise ValueError(f"accounts[{i}].enabled must be a boolean when present")
        accounts.append(
            AccountConfig(
                account_id=aid,
                display_nickname=str(a.get("display_nickname") or ""),
                enabled=enabled,
                remark=str(a.get("remark") or ""),
                imported_at=_parse_imported_at(a.get("imported_at")),
                room_enter_count=int(a.get("room_enter_count", 0)),
                already_following_anchor=bool(a.get("already_following_anchor", False)),
                seconds_since_last_message_global=float(
                    a.get("seconds_since_last_message_global", 30.0)
                ),
                device_id=str(a.get("device_id") or "").strip(),
                max_messages_per_day=(
                    int(a["max_messages_per_day"]) if a.get("max_messages_per_day") is not None else None
                ),
                max_messages_per_session=(
                    int(a["max_messages_per_session"])
                    if a.get("max_messages_per_session") is not None
                    else None
                ),
                max_presence_minutes=(
                    int(a["max_presence_minutes"]) if a.get("max_presence_minutes") is not None else None
                ),
                wechat_identity=_parse_wechat_identity(a.get("wechat_identity"), index=i),
                wechat_android_user=(
                    int(a["wechat_android_user"])
                    if a.get("wechat_android_user") is not None
                    else None
                ),
                wechat_package=str(a.get("wechat_package") or "").strip(),
            )
        )
    return accounts


def _parse_wechat_identity(raw: Any, *, index: int) -> str:
    from wechat_channel_live.wechat_identity import normalize_wechat_identity

    if raw is None or raw == "":
        return "main"
    try:
        return normalize_wechat_identity(raw)
    except ValueError as exc:
        raise ValueError(f"accounts[{index}].wechat_identity: {exc}") from exc


def find_account(cfg: SchedulingConfig, account_id: str) -> Optional[AccountConfig]:
    aid = str(account_id or "").strip()
    if not aid:
        return None
    for account in cfg.accounts:
        if account.account_id == aid:
            return account
    return None


def _parse_devices(raw: Dict[str, Any]) -> List[DeviceConfig]:
    """仅从 ``devices[]`` 解析设备列表（不再支持命令行 / 环境变量 / 根级 device_id）。"""
    devices_in = raw.get("devices")
    if devices_in is None:
        return []
    if not isinstance(devices_in, list):
        raise ValueError("'devices' must be a list")

    devices: List[DeviceConfig] = []
    for i, d in enumerate(devices_in):
        if not isinstance(d, dict):
            raise ValueError(f"devices[{i}] must be an object")
        did = d.get("device_id")
        if did is not None and not isinstance(did, str):
            raise ValueError(f"devices[{i}].device_id must be a string when present")
        did_str = str(did or "").strip()
        enabled = d.get("enabled", True)
        if not isinstance(enabled, bool):
            raise ValueError(f"devices[{i}].enabled must be a boolean when present")
        ids = d.get("account_ids") or []
        if ids is not None and not isinstance(ids, list):
            raise ValueError(f"devices[{i}].account_ids must be a list")
        ui = d.get("wechat_ui")
        if ui is not None and not isinstance(ui, dict):
            raise ValueError(f"devices[{i}].wechat_ui must be an object")
        appium_port = d.get("appium_port")
        if appium_port is not None:
            appium_port = int(appium_port)
        system_port = d.get("system_port")
        if system_port is not None:
            system_port = int(system_port)
        appium_host = d.get("appium_host")
        appium_caps = d.get("appium_caps") or {}
        if appium_caps is not None and not isinstance(appium_caps, dict):
            raise ValueError(f"devices[{i}].appium_caps must be an object")
        devices.append(
            DeviceConfig(
                device_id=did_str,
                account_ids=[str(x) for x in ids],
                wechat_ui=dict(ui or {}),
                enabled=enabled,
                appium_host=str(appium_host or "").strip(),
                appium_port=appium_port,
                system_port=system_port,
                appium_caps=dict(appium_caps or {}),
            )
        )
    return devices


def parse_scheduling_config(raw: Dict[str, Any]) -> SchedulingConfig:
    if not isinstance(raw, dict):
        raise ValueError("config root must be a JSON object")

    metrics_source = str(raw.get("metrics_source") or "auto_live").strip().lower()
    if metrics_source not in ("auto_live", "redis", "inline", "auto"):
        raise ValueError("metrics_source must be one of: auto_live, redis, inline, auto")

    scheduler_raw = raw.get("scheduler")
    if scheduler_raw is not None and not isinstance(scheduler_raw, dict):
        raise ValueError("scheduler must be an object when present")
    max_m = _resolve_max_accounts_per_room(raw, scheduler_raw or {})

    rooms_in = raw.get("rooms") or []
    if not isinstance(rooms_in, list):
        raise ValueError("'rooms' must be a list")
    if metrics_source not in ("auto_live", "auto") and not rooms_in:
        raise ValueError("'rooms' must be non-empty unless metrics_source=auto_live")

    rooms: List[RoomConfig] = []
    for i, r in enumerate(rooms_in):
        if not isinstance(r, dict):
            raise ValueError(f"rooms[{i}] must be an object")
        rid = r.get("id")
        if not rid or not isinstance(rid, str):
            raise ValueError(f"rooms[{i}].id is required (string)")
        rooms.append(
            RoomConfig(
                id=rid,
                name=str(r.get("name") or rid),
                target_active_accounts=int(r.get("target_active_accounts", max_m)),
                current_active_accounts=int(r.get("current_active_accounts", 0)),
                metrics=dict(r.get("metrics") or {}) if isinstance(r.get("metrics"), dict) else {},
            )
        )

    acc_in = raw.get("accounts") or []
    if not isinstance(acc_in, list) or not acc_in:
        raise ValueError("'accounts' must be a non-empty list")
    accounts = _parse_accounts(raw)

    devices = _normalize_device_account_bindings(_parse_devices(raw), accounts)

    ui = raw.get("wechat_ui")
    if ui is not None and not isinstance(ui, dict):
        raise ValueError("wechat_ui must be an object when present")
    redis_raw = raw.get("redis")
    if redis_raw is not None and not isinstance(redis_raw, dict):
        raise ValueError("redis must be an object when present")
    auto_live_raw = raw.get("auto_live")
    if auto_live_raw is not None and not isinstance(auto_live_raw, dict):
        raise ValueError("auto_live must be an object when present")
    demand_score_raw = raw.get("demand_score")
    if demand_score_raw is not None and not isinstance(demand_score_raw, dict):
        raise ValueError("demand_score must be an object when present")
    participation_raw = raw.get("participation_probability")
    if participation_raw is not None and not isinstance(participation_raw, dict):
        raise ValueError("participation_probability must be an object when present")
    strategy_raw = raw.get("scheduling_strategy")
    if strategy_raw is not None and not isinstance(strategy_raw, dict):
        raise ValueError("scheduling_strategy must be an object when present")
    rpa_raw = raw.get("rpa")
    if rpa_raw is not None and not isinstance(rpa_raw, dict):
        raise ValueError("rpa must be an object when present")
    account_policy_raw = raw.get("account_policy")
    if account_policy_raw is not None and not isinstance(account_policy_raw, dict):
        raise ValueError("account_policy must be an object when present")
    behavior_a_raw = raw.get("behavior_a")
    if behavior_a_raw is not None and not isinstance(behavior_a_raw, dict):
        raise ValueError("behavior_a must be an object when present")
    behavior_b_raw = raw.get("behavior_b")
    if behavior_b_raw is not None and not isinstance(behavior_b_raw, dict):
        raise ValueError("behavior_b must be an object when present")
    behavior_c_raw = raw.get("behavior_c")
    if behavior_c_raw is not None and not isinstance(behavior_c_raw, dict):
        raise ValueError("behavior_c must be an object when present")
    timeline_raw = raw.get("timeline")
    if timeline_raw is not None and not isinstance(timeline_raw, dict):
        raise ValueError("timeline must be an object when present")

    return SchedulingConfig(
        devices=devices,
        wechat_ui=dict(ui or {}),
        rooms=rooms,
        accounts=accounts,
        metrics_source=metrics_source,
        redis=dict(redis_raw or {}),
        auto_live=dict(auto_live_raw or {}),
        max_accounts_per_room=max_m,
        scheduler=dict(scheduler_raw or {}),
        demand_score=dict(demand_score_raw or {}),
        scheduling_strategy=dict(strategy_raw or {}),
        participation_probability=dict(participation_raw or {}),
        rpa=dict(rpa_raw or {}),
        account_policy=dict(account_policy_raw or {}),
        behavior_a=dict(behavior_a_raw or {}),
        behavior_b=dict(behavior_b_raw or {}),
        behavior_c=dict(behavior_c_raw or {}),
        timeline=dict(timeline_raw or {}),
    )


def _normalize_device_account_bindings(
    devices: List[DeviceConfig],
    accounts: List[AccountConfig],
) -> List[DeviceConfig]:
    """补全设备与账号绑定：devices[].account_ids > 账号级 device_id > 单设备绑定全部账号。"""
    if not devices:
        return devices

    assigned: set[str] = set()
    normalized: List[DeviceConfig] = []
    for dev in devices:
        ids = list(dev.account_ids)
        if not ids:
            ids = [a.account_id for a in accounts if a.device_id == dev.device_id]
        if not ids and len(devices) == 1:
            ids = [a.account_id for a in accounts if not a.device_id]
        if not ids and len(devices) == 1:
            ids = [a.account_id for a in accounts]
        normalized.append(replace(dev, account_ids=ids))
        assigned.update(ids)

    for acc in accounts:
        if acc.device_id and acc.account_id not in assigned:
            matched = next((d for d in normalized if d.device_id == acc.device_id), None)
            if matched is None:
                normalized.append(
                    DeviceConfig(device_id=acc.device_id, account_ids=[acc.account_id])
                )
            elif acc.account_id not in matched.account_ids:
                normalized = [
                    replace(d, account_ids=d.account_ids + [acc.account_id])
                    if d.device_id == acc.device_id
                    else d
                    for d in normalized
                ]
            assigned.add(acc.account_id)

    return normalized


def device_for_account(cfg: SchedulingConfig, account_id: str) -> Optional[str]:
    for dev in cfg.devices:
        if account_id in dev.account_ids:
            return dev.device_id
    acc = next((a for a in cfg.accounts if a.account_id == account_id), None)
    if acc and acc.device_id:
        return acc.device_id
    if len(cfg.devices) == 1:
        return cfg.devices[0].device_id
    return None


def require_devices(cfg: SchedulingConfig) -> List[DeviceConfig]:
    """真机 RPA 前校验：devices 必须在 scheduling_config.json 中配置且已启用。"""
    devs = active_devices(cfg)
    if not devs:
        if cfg.devices:
            raise ValueError(
                f"devices[] 已声明但无可用设备（需 enabled=true 且 device_id 非空）。"
                f"请编辑 {CONFIG_FILE_PATH}。"
            )
        raise ValueError(
            f"未配置 Android 设备。请编辑 {CONFIG_FILE_PATH} 中的 devices[]，"
            "为每台手机填写 device_id 与 account_ids。"
        )
    return devs


def resolve_device_serial(device: Optional[str], cfg: Optional[SchedulingConfig] = None) -> str:
    """
    解析 Appium 使用的设备序列号。

    优先使用显式传入的 ``device``；否则从 ``scheduling_config.json`` 读取（仅一台时）。
    """
    if device and str(device).strip():
        return str(device).strip()

    loaded = cfg or load_scheduling_config()
    devs = require_devices(loaded)
    if len(devs) == 1:
        return devs[0].device_id
    raise ValueError(
        f"未指定 device，且 {CONFIG_FILE_PATH} 中配置了 {len(devs)} 台设备。"
        "真机流程请通过 devices[] 逐台调用，或仅保留一台设备。"
    )


_LEGACY_CONFIG_FILENAMES = frozenset(
    {
        "scheduling_config.template.json",
        "demo_scheduling_config.example.json",
        "wechat_channel_live_config.json",
        "wechat_channel_live_demo_config.json",
    }
)


def _resolve_config_path(explicit_path: Optional[str] = None) -> Path:
    """解析配置文件路径，兼容旧文件名与相对路径。"""
    if not explicit_path or not explicit_path.strip():
        if CONFIG_FILE_PATH.is_file():
            return CONFIG_FILE_PATH
        raise FileNotFoundError(
            f"未找到调度配置文件: {CONFIG_FILE_PATH}。"
            "请创建该文件或在环境变量 WECHAT_SCHEDULING_CONFIG 中指定路径。"
        )

    raw = explicit_path.strip()
    p = Path(raw).expanduser()

    if p.name in _LEGACY_CONFIG_FILENAMES or p.name.endswith(".template.json"):
        canonical = CONFIG_FILE_PATH if p.name != CONFIG_FILE_PATH.name else p.parent / CONFIG_FILE_PATH.name
        if not canonical.is_file() and p.parent / "scheduling_config.json" == canonical:
            canonical = p.parent / "scheduling_config.json"
        if canonical.is_file():
            import logging

            logging.getLogger(__name__).warning(
                "配置文件 %s 已废弃，已自动改用 %s",
                p.name,
                canonical,
            )
            return canonical.resolve()

    candidates: List[Path] = [p]
    if not p.is_absolute():
        candidates.extend(
            [
                _REPO_ROOT / p,
                _MODULE_DIR / p.name,
                _MODULE_DIR / "scheduling_config.json",
                CONFIG_FILE_PATH,
            ]
        )
    else:
        candidates.append(CONFIG_FILE_PATH)

    seen: set[str] = set()
    for candidate in candidates:
        key = str(candidate.resolve()) if candidate.exists() else str(candidate)
        if key in seen:
            continue
        seen.add(key)
        if candidate.is_file():
            return candidate.resolve()

    hint = CONFIG_FILE_PATH.resolve()
    raise FileNotFoundError(
        f"scheduling config not found: {p}\n"
        f"当前项目唯一配置文件为: {hint}\n"
        f"请使用: python -m wechat_channel_live.main --config {hint} ..."
        f"或直接省略 --config（默认读取该文件）。"
    )


def load_scheduling_config(explicit_path: Optional[str] = None) -> SchedulingConfig:
    """
    加载顺序：显式 ``--config`` → ``WECHAT_SCHEDULING_CONFIG`` →
    ``wechat_channel_live/scheduling_config.json``。
    """
    if explicit_path and explicit_path.strip():
        p = _resolve_config_path(explicit_path)
        raw = json.loads(p.read_text(encoding="utf-8"))
        return parse_scheduling_config(raw)

    env_p = os.environ.get("WECHAT_SCHEDULING_CONFIG", "").strip()
    if env_p:
        p = _resolve_config_path(env_p)
        raw = json.loads(p.read_text(encoding="utf-8"))
        return parse_scheduling_config(raw)

    p = _resolve_config_path(None)
    raw = json.loads(p.read_text(encoding="utf-8"))
    return parse_scheduling_config(raw)
