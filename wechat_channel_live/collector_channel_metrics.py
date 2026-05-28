# -*- coding: utf-8 -*-
"""
数据采集层 — 视频号助手「数据大屏」近 5min 趋势（模块二 2.2）。

- **Redis**（推荐）：``fetch_live_metrics`` → ``collector_redis_metrics``
- **占位**：无 Redis 或读取失败时使用 ``fetch_live_metrics_placeholder``
"""

from __future__ import annotations

from typing import Optional

from wechat_channel_live.config import RedisMetricsConfig
from wechat_channel_live.interfaces import LiveMetricsSnapshot


def fetch_live_metrics_placeholder(room_id: str) -> LiveMetricsSnapshot:
    """占位指标（全零），用于 Redis 未启用或读取失败时的回退。"""
    return LiveMetricsSnapshot(
        room_id=room_id,
        avg_online_users=0.0,
        comments_5m=0,
        likes_5m=0,
        comment_rate=0.0,
        comment_user_rate=0.0,
        like_rate=0.0,
        like_user_rate=0.0,
        heat_total=0.0,
        exposure_users=0,
        new_follows_5m=0,
    )


def fetch_live_metrics(
    room_id: str,
    *,
    redis_cfg: Optional[RedisMetricsConfig] = None,
    use_redis: bool = True,
) -> LiveMetricsSnapshot:
    """
    统一入口：优先从 Redis 读取打分指标。

    ``use_redis=False`` 或 ``redis_cfg.enabled=False`` 时返回占位数据。
    """
    cfg = redis_cfg or RedisMetricsConfig()
    if use_redis and cfg.enabled:
        from wechat_channel_live.collector_redis_metrics import fetch_live_metrics_from_redis

        return fetch_live_metrics_from_redis(room_id, cfg)
    return fetch_live_metrics_placeholder(room_id)
