# -*- coding: utf-8 -*-
"""调度服务 JSON 配置加载与数据结构。"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field, replace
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
    room_enter_count: int = 0
    already_following_anchor: bool = False
    seconds_since_last_message_global: float = 30.0
    device_id: str = ""
    max_messages_per_day: Optional[int] = None
    max_messages_per_session: Optional[int] = None
    max_presence_minutes: Optional[int] = None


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
    """真机 RPA 并发与多直播间进房策略（``scheduling_config.json`` → ``rpa`` 段）。"""

    concurrent_devices: bool = False
    max_concurrent_devices: int = 0
    multi_room_per_device: bool = True
    max_rooms_per_device_per_cycle: int = 0
    device_startup_stagger_sec: float = 2.0
    concurrent_min_stagger_sec: float = 15.0
    concurrent_min_stagger_sec: float = 15.0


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
    return replace(base, max_accounts_per_room=cfg.max_accounts_per_room)


def build_account_policy_config(cfg: SchedulingConfig) -> Any:
    """从 ``SchedulingConfig.account_policy`` 解析账号策略。"""
    from wechat_channel_live.config import parse_account_policy_config

    return parse_account_policy_config(cfg.account_policy or None)


def build_behavior_a_config(cfg: SchedulingConfig) -> Any:
    """构建行为 A 配置，发言最小间隔与账号策略对齐。"""
    from wechat_channel_live.config import BehaviorAConfig

    policy = build_account_policy_config(cfg)
    return BehaviorAConfig(
        min_demand_score_to_act=0.0,
        danmu_density_threshold=0.0,
        min_interval_between_messages_sec=policy.min_gap_between_messages_minutes * 60.0,
    )


def build_rpa_concurrency_config(cfg: SchedulingConfig) -> RpaConcurrencyConfig:
    """从 ``SchedulingConfig.rpa`` 解析 RPA 并发策略。"""
    raw = cfg.rpa or {}
    return RpaConcurrencyConfig(
        concurrent_devices=bool(raw.get("concurrent_devices", False)),
        max_concurrent_devices=max(0, int(raw.get("max_concurrent_devices", 0))),
        multi_room_per_device=bool(raw.get("multi_room_per_device", True)),
        max_rooms_per_device_per_cycle=max(0, int(raw.get("max_rooms_per_device_per_cycle", 0))),
        device_startup_stagger_sec=max(0.0, float(raw.get("device_startup_stagger_sec", 2.0))),
        concurrent_min_stagger_sec=max(0.0, float(raw.get("concurrent_min_stagger_sec", 15.0))),
    )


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
            "C_avg": 0.003,
            "L_avg": 0.005,
            "U_avg": 45,
            "score_bands": [
                {"max_ratio": 0.5, "score": 100},
                {"max_ratio": 0.8, "score": 80},
                {"max_ratio": 1.0, "score": 60},
                {"max_ratio": 1.2, "score": 40},
                {"max_ratio": None, "score": 20},
            ],
        },
        "scheduling_strategy": {
            "tiers": [
                {"min_demand_score": 80, "target_accounts": "M", "probability": 0.80},
                {"min_demand_score": 60, "target_accounts": "M", "probability": 0.65},
                {"min_demand_score": 40, "target_accounts": "min_M_1", "probability": 0.50},
                {"min_demand_score": 20, "target_accounts": "min_M_1", "probability": 0.25},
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
        },
        "account_policy": {
            "max_presence_minutes": 30,
            "max_messages_per_session": 5,
            "max_messages_per_day": 80,
            "cooldown_after_exit_minutes": 10,
            "min_gap_between_messages_minutes": 1.5,
        },
        "rpa": {
            "concurrent_devices": False,
            "max_concurrent_devices": 0,
            "multi_room_per_device": True,
            "max_rooms_per_device_per_cycle": 0,
            "device_startup_stagger_sec": 2.0,
        },
        "devices": [],
        "wechat_ui": {"live_message": "哈喽，第一次看"},
        "rooms": [],
        "accounts": [
            {
                "account_id": "acc_1",
                "display_nickname": "水军1",
                "room_enter_count": 6,
                "already_following_anchor": False,
                "seconds_since_last_message_global": 30.0,
            }
        ],
    }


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
    accounts: List[AccountConfig] = []
    for i, a in enumerate(acc_in):
        if not isinstance(a, dict):
            raise ValueError(f"accounts[{i}] must be an object")
        aid = a.get("account_id")
        if not aid or not isinstance(aid, str):
            raise ValueError(f"accounts[{i}].account_id is required (string)")
        accounts.append(
            AccountConfig(
                account_id=aid,
                display_nickname=str(a.get("display_nickname") or ""),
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
            )
        )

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
