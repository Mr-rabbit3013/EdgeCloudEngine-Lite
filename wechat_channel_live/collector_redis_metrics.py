# -*- coding: utf-8 -*-
"""
数据采集层 — 从 Redis 读取视频号助手「数据大屏」近 5min 趋势（调度 Step1 打分用）。

Redis Key 约定（伪代码，待采集服务落库后按实际 key 调整）::

    # 方式 A：Hash，单直播间指标
    HGETALL wechat:live:metrics:{room_id}
    字段: avg_online_users, comments_5m, likes_5m, comment_rate, like_rate,
          heat_total, exposure_users, new_follows_5m

    # 方式 B：JSON 字符串
    GET wechat:live:metrics:{room_id}
    {"avg_online_users": 28, "comment_rate": 0.001, ...}

连接参数见 ``RedisMetricsConfig``；可通过环境变量覆盖（``REDIS_HOST`` 等）。
"""

from __future__ import annotations

import json
import logging
import os
from typing import Any, Dict, Optional

from wechat_channel_live.config import RedisMetricsConfig
from wechat_channel_live.interfaces import LiveMetricsSnapshot

logger = logging.getLogger(__name__)

# 伪代码：默认 key 模板与存储类型（hash | json）
_DEFAULT_KEY_TEMPLATE = "wechat:live:metrics:{room_id}"
_DEFAULT_STORAGE = "hash"


def redis_config_from_env(base: Optional[RedisMetricsConfig] = None) -> RedisMetricsConfig:
    """环境变量覆盖 JSON/默认配置。"""
    cfg = base or RedisMetricsConfig()
    host = os.environ.get("REDIS_HOST", "").strip()
    port = os.environ.get("REDIS_PORT", "").strip()
    password = os.environ.get("REDIS_PASSWORD", "").strip()
    db = os.environ.get("REDIS_DB", "").strip()
    key_tpl = os.environ.get("REDIS_METRICS_KEY_TEMPLATE", "").strip()
    storage = os.environ.get("REDIS_METRICS_STORAGE", "").strip()
    kwargs: Dict[str, Any] = {}
    if host:
        kwargs["host"] = host
    if port:
        kwargs["port"] = int(port)
    if password:
        kwargs["password"] = password
    if db:
        kwargs["db"] = int(db)
    if key_tpl:
        kwargs["key_template"] = key_tpl
    if storage in ("hash", "json"):
        kwargs["storage"] = storage
    if not kwargs:
        return cfg
    from dataclasses import replace

    return replace(cfg, **kwargs)


def _metrics_key(room_id: str, cfg: RedisMetricsConfig) -> str:
    return cfg.key_template.format(room_id=room_id)


def _parse_hash_payload(raw: Dict[bytes, bytes] | Dict[str, str], room_id: str) -> LiveMetricsSnapshot:
    """将 Redis Hash 字段解析为 ``LiveMetricsSnapshot``。"""
    data: Dict[str, Any] = {"room_id": room_id}
    for k, v in raw.items():
        key = k.decode("utf-8") if isinstance(k, bytes) else str(k)
        val = v.decode("utf-8") if isinstance(v, bytes) else str(v)
        data[key] = val
    return _dict_to_snapshot(data, room_id)


def _dict_to_snapshot(data: Dict[str, Any], room_id: str) -> LiveMetricsSnapshot:
    def _f(name: str, default: float = 0.0) -> float:
        v = data.get(name, default)
        try:
            return float(v)
        except (TypeError, ValueError):
            return default

    def _i(name: str, default: int = 0) -> int:
        v = data.get(name, default)
        try:
            return int(float(v))
        except (TypeError, ValueError):
            return default

    return LiveMetricsSnapshot(
        room_id=room_id,
        avg_online_users=_f("avg_online_users"),
        comments_5m=_i("comments_5m"),
        likes_5m=_i("likes_5m"),
        comment_rate=_f("comment_rate", _f("comment_user_rate")),
        comment_user_rate=_f("comment_user_rate", _f("comment_rate")),
        like_rate=_f("like_rate", _f("like_user_rate")),
        like_user_rate=_f("like_user_rate", _f("like_rate")),
        heat_total=_f("heat_total"),
        exposure_users=_i("exposure_users"),
        new_follows_5m=_i("new_follows_5m"),
    )


def _read_from_redis(room_id: str, cfg: RedisMetricsConfig) -> Optional[LiveMetricsSnapshot]:
    """
    伪代码实现：按 ``storage`` 从 Redis 读取并解析。

    生产环境请与采集服务约定真实 key/字段名后，仅改 ``key_template`` / 解析逻辑。
    """
    try:
        import redis  # type: ignore
    except ImportError as e:
        raise ImportError("读取 Redis 指标需要安装 redis 包: pip install redis") from e

    client = redis.Redis(
        host=cfg.host,
        port=cfg.port,
        password=cfg.password or None,
        db=cfg.db,
        decode_responses=(cfg.storage == "json"),
        socket_connect_timeout=cfg.socket_timeout_sec,
        socket_timeout=cfg.socket_timeout_sec,
    )
    key = _metrics_key(room_id, cfg)

    # --- 伪代码：按存储类型分支 ---
    if cfg.storage == "json":
        # GET wechat:live:metrics:{room_id} -> JSON
        raw = client.get(key)
        if raw is None:
            logger.warning("[Redis] key 不存在: %s", key)
            return None
        if isinstance(raw, bytes):
            raw = raw.decode("utf-8")
        payload = json.loads(raw) if isinstance(raw, str) else raw
        if not isinstance(payload, dict):
            logger.warning("[Redis] JSON 非对象: %s", key)
            return None
        payload.setdefault("room_id", room_id)
        return _dict_to_snapshot(payload, room_id)

    # HGETALL wechat:live:metrics:{room_id}
    client_hash = redis.Redis(
        host=cfg.host,
        port=cfg.port,
        password=cfg.password or None,
        db=cfg.db,
        decode_responses=False,
        socket_connect_timeout=cfg.socket_timeout_sec,
        socket_timeout=cfg.socket_timeout_sec,
    )
    raw_hash = client_hash.hgetall(key)
    if not raw_hash:
        logger.warning("[Redis] Hash 为空或 key 不存在: %s", key)
        return None
    return _parse_hash_payload(raw_hash, room_id)


def fetch_live_metrics_from_redis(
    room_id: str,
    cfg: Optional[RedisMetricsConfig] = None,
) -> LiveMetricsSnapshot:
    """
    从 Redis 拉取直播间近 5min 指标；失败时返回全零占位并打日志。

    伪代码阶段：若 key 不存在，可先在 Redis 写入测试数据，例如::

        HSET wechat:live:metrics:room_live avg_online_users 28 comment_rate 0.001 ...
    """
    cfg = redis_config_from_env(cfg)
    if not cfg.enabled:
        from wechat_channel_live.collector_channel_metrics import fetch_live_metrics_placeholder

        return fetch_live_metrics_placeholder(room_id)

    try:
        snap = _read_from_redis(room_id, cfg)
        if snap is not None:
            return snap
    except Exception as e:
        logger.exception("[Redis] 读取直播间指标失败 room_id=%s: %s", room_id, e)

    logger.warning("[Redis] 回退占位指标 room_id=%s", room_id)
    from wechat_channel_live.collector_channel_metrics import fetch_live_metrics_placeholder

    return fetch_live_metrics_placeholder(room_id)


def fetch_live_metrics_many_from_redis(
    room_ids: list[str],
    cfg: Optional[RedisMetricsConfig] = None,
) -> Dict[str, LiveMetricsSnapshot]:
    """批量读取多个直播间指标。"""
    return {rid: fetch_live_metrics_from_redis(rid, cfg) for rid in room_ids}
