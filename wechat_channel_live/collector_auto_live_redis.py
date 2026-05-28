# -*- coding: utf-8 -*-
"""
从 auto_live Redis 读取直播间静态信息与指标队列，转换为调度打分用的 ``LiveMetricsSnapshot``。

Key 约定（与 master_engine / perception 对齐）::

    HGETALL auto_live:live_rooms          # 所有在线直播间
    LRANGE auto_live:live_metrics -N -1   # 指标事件（部分环境为 ZSET，score=时间戳）
    LRANGE auto_live:bus:events:{live_id} # 单直播间事件流（可选）
"""

from __future__ import annotations

import json
import logging
import os
import time
from dataclasses import dataclass, field, replace
from typing import Any, Dict, List, Optional, Tuple

from wechat_channel_live.config import AutoLiveRedisConfig
from wechat_channel_live.interfaces import LiveMetricsSnapshot

logger = logging.getLogger(__name__)

# 上一轮 cumulative 快照，用于计算 5min 增量
CumulativeSnapshot = Dict[str, int]


@dataclass
class AutoLiveRoomRecord:
    """``auto_live:live_rooms`` hash 中单条直播间记录。"""

    live_id: str
    room_id: str
    game_name: str
    game_id: str
    live_description: str
    txvideo_nickname: str
    anchor_nickname: str
    started_at: float
    raw: Dict[str, Any] = field(default_factory=dict)

    @property
    def live_room_name(self) -> str:
        """调度/RPA 进房搜索使用的直播间名称（视频号昵称优先）。"""
        return self.txvideo_nickname or self.anchor_nickname or self.live_description or self.game_name or self.live_id


def auto_live_config_from_env(base: Optional[AutoLiveRedisConfig] = None) -> AutoLiveRedisConfig:
    """环境变量覆盖 JSON/默认配置。"""
    cfg = base or AutoLiveRedisConfig()
    kwargs: Dict[str, Any] = {}
    host = os.environ.get("REDIS_HOST", "").strip()
    port = os.environ.get("REDIS_PORT", "").strip()
    password = os.environ.get("REDIS_PASSWORD", "").strip()
    db = os.environ.get("REDIS_DB", "").strip()
    if host:
        kwargs["host"] = host
    if port:
        kwargs["port"] = int(port)
    if password:
        kwargs["password"] = password
    if db:
        kwargs["db"] = int(db)
    rooms_key = os.environ.get("REDIS_LIVE_ROOMS_KEY", "").strip()
    metrics_key = os.environ.get("REDIS_LIVE_METRICS_KEY", "").strip()
    if rooms_key:
        kwargs["live_rooms_key"] = rooms_key
    if metrics_key:
        kwargs["live_metrics_key"] = metrics_key
    if not kwargs:
        return cfg
    return replace(cfg, **kwargs)


def _parse_auto_live_config(raw: Dict[str, Any]) -> AutoLiveRedisConfig:
    base = AutoLiveRedisConfig()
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
    if raw.get("live_rooms_key"):
        kwargs["live_rooms_key"] = str(raw["live_rooms_key"])
    if raw.get("live_metrics_key"):
        kwargs["live_metrics_key"] = str(raw["live_metrics_key"])
    if raw.get("event_bus_key_template"):
        kwargs["event_bus_key_template"] = str(raw["event_bus_key_template"])
    if raw.get("event_bus_topic_key_template"):
        kwargs["event_bus_topic_key_template"] = str(raw["event_bus_topic_key_template"])
    if raw.get("event_bus_comment_key_template"):
        kwargs["event_bus_comment_key_template"] = str(raw["event_bus_comment_key_template"])
    if raw.get("water_reply_url"):
        kwargs["water_reply_url"] = str(raw["water_reply_url"])
    if raw.get("water_reply_timeout_sec") is not None:
        kwargs["water_reply_timeout_sec"] = float(raw["water_reply_timeout_sec"])
    if raw.get("socket_timeout_sec") is not None:
        kwargs["socket_timeout_sec"] = float(raw["socket_timeout_sec"])
    if raw.get("metrics_queue_scan_count") is not None:
        kwargs["metrics_queue_scan_count"] = int(raw["metrics_queue_scan_count"])
    return replace(base, **kwargs)


def parse_auto_live_redis_config(raw: Optional[Dict[str, Any]]) -> AutoLiveRedisConfig:
    """从 JSON 的 ``auto_live`` 或 ``redis`` 段解析配置。"""
    if not raw:
        return AutoLiveRedisConfig()
    return auto_live_config_from_env(_parse_auto_live_config(raw))


def _redis_client(cfg: AutoLiveRedisConfig):
    try:
        import redis  # type: ignore
    except ImportError as e:
        raise ImportError("读取 auto_live Redis 需要安装 redis 包: pip install redis") from e
    return redis.Redis(
        host=cfg.host,
        port=cfg.port,
        password=cfg.password or None,
        db=cfg.db,
        decode_responses=True,
        socket_connect_timeout=cfg.socket_timeout_sec,
        socket_timeout=cfg.socket_timeout_sec,
    )


def _decode_json(value: Any) -> Optional[Dict[str, Any]]:
    if value is None:
        return None
    if isinstance(value, dict):
        return value
    if isinstance(value, str):
        try:
            parsed = json.loads(value)
        except json.JSONDecodeError:
            logger.warning("[auto_live] JSON 解析失败: %s", value[:120])
            return None
        return parsed if isinstance(parsed, dict) else None
    return None


def _int(data: Dict[str, Any], key: str, default: int = 0) -> int:
    v = data.get(key, default)
    try:
        return int(float(v))
    except (TypeError, ValueError):
        return default


def _float(data: Dict[str, Any], key: str, default: float = 0.0) -> float:
    v = data.get(key, default)
    try:
        return float(v)
    except (TypeError, ValueError):
        return default


def _metrics_block(data: Dict[str, Any]) -> Dict[str, Any]:
    """``payload.data.metrics`` 或扁平 ``data``（兼容旧格式）。"""
    metrics = data.get("metrics")
    if isinstance(metrics, dict):
        return metrics
    return data


def _percentages_block(data: Dict[str, Any]) -> Dict[str, Any]:
    """``payload.data.percentages``。"""
    percentages = data.get("percentages")
    if isinstance(percentages, dict):
        return percentages
    return {}


def parse_live_room_record(hash_field: str, raw_value: Any) -> Optional[AutoLiveRoomRecord]:
    """解析 ``auto_live:live_rooms`` 单条 hash 值。"""
    obj = _decode_json(raw_value)
    if not obj:
        return None
    live_room = obj.get("live_room") or {}
    anchor = obj.get("anchor") or {}
    live_id = str(live_room.get("live_id") or hash_field or "").strip()
    if not live_id:
        return None
    txvideo_nickname = str(anchor.get("txvideo_nickname") or "").strip()
    wx_nickname = str(anchor.get("wx_nickname") or "").strip()
    return AutoLiveRoomRecord(
        live_id=live_id,
        room_id=str(obj.get("room_id") or live_id),
        game_name=str(obj.get("game_name") or ""),
        game_id=str(obj.get("game_id") or ""),
        live_description=str(live_room.get("live_description") or obj.get("game_name") or live_id),
        txvideo_nickname=txvideo_nickname,
        anchor_nickname=txvideo_nickname or wx_nickname,
        started_at=_float(obj, "started_at"),
        raw=obj,
    )


def fetch_live_rooms_from_redis(cfg: Optional[AutoLiveRedisConfig] = None) -> List[AutoLiveRoomRecord]:
    """读取 ``auto_live:live_rooms`` 中所有在线直播间。"""
    cfg = auto_live_config_from_env(cfg)
    if not cfg.enabled:
        return []
    client = _redis_client(cfg)
    raw_hash = client.hgetall(cfg.live_rooms_key)
    if not raw_hash:
        logger.info("[auto_live] 无在线直播间: %s", cfg.live_rooms_key)
        return []
    rooms: List[AutoLiveRoomRecord] = []
    for hash_field, value in raw_hash.items():
        rec = parse_live_room_record(str(hash_field), value)
        if rec is not None:
            rooms.append(rec)
    logger.info("[auto_live] 发现 %d 个在线直播间", len(rooms))
    return rooms


def _extract_metrics_payload(event: Dict[str, Any]) -> Optional[Tuple[str, Dict[str, Any]]]:
    """从 live_metrics 队列事件中提取 live_id 与 payload。"""
    if event.get("event_type") != "live_metrics":
        return None
    payload = event.get("payload")
    if not isinstance(payload, dict):
        return None
    live_room = payload.get("live_room") or {}
    live_id = str(live_room.get("live_id") or "").strip()
    if not live_id:
        return None
    return live_id, payload


def fetch_latest_metrics_by_live_id(
    cfg: Optional[AutoLiveRedisConfig] = None,
) -> Dict[str, Dict[str, Any]]:
    """
    扫描 ``auto_live:live_metrics`` 有序集合尾部，返回各 live_id 最新一条 payload。

    生产环境该 key 为 ZSET（score=时间戳，member=JSON 事件），只读不消费。
    """
    cfg = auto_live_config_from_env(cfg)
    if not cfg.enabled:
        return {}
    client = _redis_client(cfg)
    n = max(1, cfg.metrics_queue_scan_count)
    key = cfg.live_metrics_key
    key_type = client.type(key)
    if key_type == "none":
        logger.info("[auto_live] 指标 key 不存在: %s", key)
        return {}

    items: List[Any] = []
    if key_type == "zset":
        items = client.zrevrange(key, 0, n - 1)
    elif key_type == "list":
        items = client.lrange(key, -n, -1)
    else:
        logger.warning("[auto_live] 不支持的指标 key 类型 %s: %s", key_type, key)
        return {}

    latest: Dict[str, Dict[str, Any]] = {}
    for raw in items:
        event = _decode_json(raw)
        if not event:
            continue
        parsed = _extract_metrics_payload(event)
        if parsed is None:
            continue
        live_id, payload = parsed
        if live_id not in latest:
            latest[live_id] = payload
    return latest


def metrics_payload_to_snapshot(
    live_id: str,
    payload: Dict[str, Any],
    *,
    prev_cumulative: Optional[CumulativeSnapshot] = None,
    interval_sec: float = 300.0,
) -> Tuple[LiveMetricsSnapshot, CumulativeSnapshot]:
    """
    将 auto_live 指标 payload 转为 ``LiveMetricsSnapshot``。

    若提供 ``prev_cumulative``，则按 cumulative 字段差分得到近一个调度周期的增量。
    """
    data = payload.get("data") or {}
    if not isinstance(data, dict):
        data = {}

    metrics = _metrics_block(data)
    percentages = _percentages_block(data)

    # 在线人数得分：仅 Redis metrics.onlineWatchUv
    avg_online = _float(metrics, "onlineWatchUv")

    # 评论率得分：仅 Redis percentages.comment_user_rate
    comment_user_rate = _float(percentages, "comment_user_rate")

    # 点赞率得分：仅 Redis percentages.like_user_rate
    like_user_rate = _float(percentages, "like_user_rate")

    cum_comments = _int(metrics, "cumulativeCommentPv")
    cum_likes = _int(metrics, "cumulativeLikePv")
    cum_follows = _int(metrics, "cumulativeNewFollowUv")

    if prev_cumulative:
        comments_5m = max(0, cum_comments - prev_cumulative.get("cumulativeCommentPv", 0))
        likes_5m = max(0, cum_likes - prev_cumulative.get("cumulativeLikePv", 0))
        new_follows_5m = max(0, cum_follows - prev_cumulative.get("cumulativeNewFollowUv", 0))
    else:
        comments_5m = 0
        likes_5m = 0
        new_follows_5m = 0

    snap = LiveMetricsSnapshot(
        room_id=live_id,
        avg_online_users=avg_online,
        comments_5m=comments_5m,
        likes_5m=likes_5m,
        comment_rate=comment_user_rate,
        comment_user_rate=comment_user_rate,
        like_rate=like_user_rate,
        like_user_rate=like_user_rate,
        heat_total=_float(metrics, "cumulativeHotQuota"),
        exposure_users=_int(metrics, "impressionUv"),
        new_follows_5m=new_follows_5m,
    )
    cumulative: CumulativeSnapshot = {
        "cumulativeCommentPv": cum_comments,
        "cumulativeLikePv": cum_likes,
        "cumulativeNewFollowUv": cum_follows,
    }
    _log_metrics_snapshot(
        live_id=live_id,
        data=data,
        snap=snap,
        prev_cumulative=prev_cumulative,
        interval_sec=interval_sec,
    )
    return snap, cumulative


def _log_metrics_snapshot(
    *,
    live_id: str,
    data: Dict[str, Any],
    snap: LiveMetricsSnapshot,
    prev_cumulative: Optional[CumulativeSnapshot],
    interval_sec: float,
) -> None:
    """记录 Redis 原始字段 → 调度指标的映射（实验观测用）。"""
    metrics = _metrics_block(data)
    percentages = _percentages_block(data)
    first_cycle = prev_cumulative is None
    logger.info(
        "[调度指标][Redis→Snapshot] live_id=%s interval=%.0fs first_cycle=%s",
        live_id,
        interval_sec,
        first_cycle,
    )
    logger.info(
        "  在线人数: field=onlineWatchUv raw=%s → avg_online_users=%.2f",
        metrics.get("onlineWatchUv"),
        snap.avg_online_users,
    )
    logger.info(
        "  评论用户率: field=comment_user_rate raw=%s → comment_user_rate=%.6f",
        percentages.get("comment_user_rate"),
        snap.comment_user_rate,
    )
    logger.info(
        "  点赞用户率: field=like_user_rate raw=%s → like_user_rate=%.6f",
        percentages.get("like_user_rate"),
        snap.like_user_rate,
    )
    logger.info(
        "  评论增量: raw(cumulativeCommentPv=%s cumulativeCommentUv=%s) prev=%s → comments_5m=%d",
        metrics.get("cumulativeCommentPv"),
        metrics.get("cumulativeCommentUv"),
        (prev_cumulative or {}).get("cumulativeCommentPv"),
        snap.comments_5m,
    )
    logger.info(
        "  点赞增量: raw(cumulativeLikePv=%s likeUv=%s) prev=%s → likes_5m=%d",
        metrics.get("cumulativeLikePv"),
        metrics.get("likeUv"),
        (prev_cumulative or {}).get("cumulativeLikePv"),
        snap.likes_5m,
    )
    logger.info(
        "  P1: heat(cumulativeHotQuota)=%s exposure(impressionUv)=%s new_follows(cumulativeNewFollowUv)=%s "
        "→ heat_total=%.1f exposure_users=%d new_follows_5m=%d",
        metrics.get("cumulativeHotQuota"),
        metrics.get("impressionUv"),
        metrics.get("cumulativeNewFollowUv"),
        snap.heat_total,
        snap.exposure_users,
        snap.new_follows_5m,
    )
    if first_cycle:
        logger.warning(
            "[调度指标] live_id=%s 首轮调度无差分基线，comments_5m/likes_5m 为 0；"
            "下一轮（间隔 %.0fs）起才会产生近5min增量",
            live_id,
            interval_sec,
        )


def fetch_room_metrics_snapshots(
    live_ids: List[str],
    cfg: Optional[AutoLiveRedisConfig] = None,
    *,
    prev_cumulative_by_live: Optional[Dict[str, CumulativeSnapshot]] = None,
    interval_sec: float = 300.0,
) -> Tuple[Dict[str, LiveMetricsSnapshot], Dict[str, CumulativeSnapshot]]:
    """批量拉取各 live_id 最新指标并转为 ``LiveMetricsSnapshot``。"""
    cfg = auto_live_config_from_env(cfg)
    latest_payloads = fetch_latest_metrics_by_live_id(cfg)
    prev_cumulative_by_live = prev_cumulative_by_live or {}
    snapshots: Dict[str, LiveMetricsSnapshot] = {}
    new_cumulative: Dict[str, CumulativeSnapshot] = dict(prev_cumulative_by_live)

    for live_id in live_ids:
        payload = latest_payloads.get(live_id)
        if payload is None:
            logger.warning("[auto_live] live_id=%s 无指标数据，使用零值占位", live_id)
            snapshots[live_id] = LiveMetricsSnapshot(room_id=live_id)
            continue
        snap, cumulative = metrics_payload_to_snapshot(
            live_id,
            payload,
            prev_cumulative=prev_cumulative_by_live.get(live_id),
            interval_sec=interval_sec,
        )
        snapshots[live_id] = snap
        new_cumulative[live_id] = cumulative

    return snapshots, new_cumulative


def fetch_event_bus_topic_payload(
    live_id: str,
    cfg: Optional[AutoLiveRedisConfig] = None,
) -> Optional[Dict[str, Any]]:
    """
    读取工程侧 Redis topic payload：``auto_live:bus:events:{live_id}:topic``（可配置）。

    支持 STRING / HASH / LIST / ZSET；未命中时回退到事件流中最新 ``topic`` 或含 ``payload`` 的事件。
    """
    cfg = auto_live_config_from_env(cfg)
    if not cfg.enabled:
        return None
    client = _redis_client(cfg)
    topic_key = cfg.event_bus_topic_key_template.format(live_id=live_id)
    key_type = client.type(topic_key)

    if key_type == "string":
        return _decode_json(client.get(topic_key))
    if key_type == "hash":
        raw_hash = client.hgetall(topic_key)
        if not raw_hash:
            return None
        if "payload" in raw_hash:
            nested = _decode_json(raw_hash.get("payload"))
            if nested:
                return nested
        return dict(raw_hash)
    if key_type == "list":
        items = client.lrange(topic_key, -1, -1)
        if items:
            return _decode_json(items[-1])
    if key_type == "zset":
        items = client.zrevrange(topic_key, 0, 0)
        if items:
            return _decode_json(items[0])

    if key_type != "none":
        logger.warning("[auto_live] topic key 类型不支持 %s: %s", key_type, topic_key)

    events = fetch_recent_events(live_id, cfg, count=30)
    for event in reversed(events):
        if not isinstance(event, dict):
            continue
        if event.get("event_type") == "topic":
            return event
        if isinstance(event.get("payload"), dict):
            return event
    return None


def fetch_event_bus_comment_payload(
    live_id: str,
    cfg: Optional[AutoLiveRedisConfig] = None,
) -> Optional[Dict[str, Any]]:
    """
    读取工程侧 Redis 自然用户弹幕 payload：``auto_live:bus:events:{live_id}:comment``（可配置）。

    支持 STRING / HASH / LIST / ZSET；未命中时回退到事件流中最新 comment/danmu 类事件。
    """
    cfg = auto_live_config_from_env(cfg)
    if not cfg.enabled:
        return None
    client = _redis_client(cfg)
    comment_key = cfg.event_bus_comment_key_template.format(live_id=live_id)
    key_type = client.type(comment_key)

    if key_type == "string":
        return _decode_json(client.get(comment_key))
    if key_type == "hash":
        raw_hash = client.hgetall(comment_key)
        if not raw_hash:
            return None
        if "payload" in raw_hash:
            nested = _decode_json(raw_hash.get("payload"))
            if nested:
                return nested
        return dict(raw_hash)
    if key_type == "list":
        items = client.lrange(comment_key, -1, -1)
        if items:
            return _decode_json(items[-1])
    if key_type == "zset":
        items = client.zrevrange(comment_key, 0, 0)
        if items:
            return _decode_json(items[0])

    if key_type != "none":
        logger.warning("[auto_live] comment key 类型不支持 %s: %s", key_type, comment_key)

    comment_types = {"comment", "danmu", "user_comment", "live_comment", "audience_comment"}
    events = fetch_recent_events(live_id, cfg, count=30)
    for event in reversed(events):
        if not isinstance(event, dict):
            continue
        et = str(event.get("event_type") or event.get("type") or "").lower()
        if et in comment_types:
            return event
        inner = event.get("payload") if isinstance(event.get("payload"), dict) else event
        if isinstance(inner, dict):
            data = inner.get("data") or inner.get("event")
            if isinstance(data, dict) and str(data.get("content") or data.get("text") or "").strip():
                return event
    return None


def fetch_recent_events(
    live_id: str,
    cfg: Optional[AutoLiveRedisConfig] = None,
    *,
    count: int = 50,
) -> List[Dict[str, Any]]:
    """读取 ``auto_live:bus:events:{live_id}`` 尾部事件（ZSET/LIST，只读）。"""
    cfg = auto_live_config_from_env(cfg)
    if not cfg.enabled:
        return []
    client = _redis_client(cfg)
    key = cfg.event_bus_key_template.format(live_id=live_id)
    key_type = client.type(key)
    if key_type == "none":
        return []

    n = max(1, count)
    if key_type == "zset":
        items = client.zrevrange(key, 0, n - 1)
    elif key_type == "list":
        items = client.lrange(key, -n, -1)
    else:
        logger.warning("[auto_live] 不支持的事件 key 类型 %s: %s", key_type, key)
        return []

    events: List[Dict[str, Any]] = []
    for raw in items:
        event = _decode_json(raw)
        if event:
            events.append(event)
    return events


def count_recent_events_by_type(
    live_id: str,
    cfg: Optional[AutoLiveRedisConfig] = None,
    *,
    since_ts: Optional[float] = None,
    count: int = 100,
) -> Dict[str, int]:
    """统计近期各事件类型数量（enter_room / comment / like / gift 等）。"""
    events = fetch_recent_events(live_id, cfg, count=count)
    since_ts = since_ts if since_ts is not None else time.time() - 300.0
    tallies: Dict[str, int] = {}
    for event in events:
        ts = _float(event, "ts")
        if ts < since_ts:
            continue
        et = str(event.get("event_type") or "")
        tallies[et] = tallies.get(et, 0) + 1
    return tallies
