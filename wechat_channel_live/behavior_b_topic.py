# -*- coding: utf-8 -*-
"""行为 B：主播话题观察窗口与自然用户响应检测。"""

from __future__ import annotations

import hashlib
import logging
import random
import time
from dataclasses import dataclass, field
from typing import Any, Dict, Iterable, Optional, Set

from wechat_channel_live.collector_auto_live_redis import (
    fetch_event_bus_topic_payload,
    fetch_recent_events,
    parse_auto_live_redis_config,
)
from wechat_channel_live.config import AutoLiveRedisConfig, BehaviorBConfig

logger = logging.getLogger(__name__)

NATURAL_COMMENT_EVENT_TYPES = frozenset(
    {"comment", "danmu", "user_comment", "live_comment", "audience_comment"}
)


@dataclass
class BehaviorBTopicSnapshot:
    """某直播间当前主播话题观察状态（供行为 B 决策）。"""

    live_id: str
    ready: bool = False
    content: str = ""
    trigger_key: str = ""
    has_natural_reply: bool = False
    window_seconds: float = 0.0
    window_end_at: float = 0.0
    redis_payload: Dict[str, Any] = field(default_factory=dict)
    reason: str = ""


@dataclass
class _HostTopicState:
    live_id: str
    trigger_key: str
    content: str
    host_ts: float
    window_seconds: float
    window_end_at: float
    has_natural_reply: bool = False
    redis_payload: Dict[str, Any] = field(default_factory=dict)
    responded_accounts: Set[str] = field(default_factory=set)


def _event_timestamp(event: Dict[str, Any]) -> float:
    for key in ("ts", "timestamp", "created_at", "event_time"):
        raw = event.get(key)
        if raw is None:
            continue
        try:
            val = float(raw)
        except (TypeError, ValueError):
            continue
        if val > 1e12:
            return val / 1000.0
        return val
    return time.time()


def extract_topic_event_from_payload(redis_payload: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    if not isinstance(redis_payload, dict):
        return {}
    inner = redis_payload.get("payload") if isinstance(redis_payload.get("payload"), dict) else redis_payload
    if not isinstance(inner, dict):
        return {}
    event_src = inner.get("data") or inner.get("event")
    if isinstance(event_src, dict):
        return dict(event_src)
    return {}


def extract_host_content(redis_payload: Optional[Dict[str, Any]]) -> str:
    event = extract_topic_event_from_payload(redis_payload)
    return str(event.get("content") or "").strip()


def topic_trigger_key(content: str, event: Dict[str, Any]) -> str:
    for key in ("trigger_id", "event_id", "id", "request_id"):
        val = event.get(key)
        if val:
            return str(val)
    digest = hashlib.sha256(content.encode("utf-8")).hexdigest()
    return digest[:16]


def passes_host_content_filter(content: str, cfg: BehaviorBConfig) -> bool:
    text = (content or "").strip()
    if len(text) < max(1, cfg.min_host_content_length):
        return False
    lowered = text.lower()
    for blocked in cfg.blocked_content_substrings:
        if blocked and blocked.lower() in lowered:
            return False
    return True


def is_natural_comment_event(
    event: Dict[str, Any],
    *,
    water_account_ids: Set[str],
    cfg: BehaviorBConfig,
) -> bool:
    if event.get("is_natural") is True:
        return True
    if event.get("is_water") is True or str(event.get("source") or "").lower() in {"water", "bot", "shuijun"}:
        return False
    et = str(event.get("event_type") or event.get("type") or "").lower()
    allowed = {t.lower() for t in cfg.natural_comment_event_types} or NATURAL_COMMENT_EVENT_TYPES
    if et not in allowed:
        return False
    for key in ("account_id", "user_id", "sender_id", "openid", "wx_id"):
        sender = str(event.get(key) or "").strip()
        if sender and sender in water_account_ids:
            return False
    content = str(event.get("content") or event.get("text") or "").strip()
    return bool(content)


def count_natural_replies_since(
    live_id: str,
    since_ts: float,
    *,
    water_account_ids: Set[str],
    cfg: BehaviorBConfig,
    auto_cfg: AutoLiveRedisConfig,
) -> int:
    events = fetch_recent_events(live_id, auto_cfg, count=cfg.natural_reply_scan_count)
    total = 0
    for event in events:
        if _event_timestamp(event) < since_ts:
            continue
        if is_natural_comment_event(event, water_account_ids=water_account_ids, cfg=cfg):
            total += 1
    return total


class BehaviorBTopicStore:
    """进程内按直播间跟踪主播话题观察窗口。"""

    def __init__(self) -> None:
        self._topics: Dict[str, _HostTopicState] = {}

    def evaluate(
        self,
        live_id: str,
        *,
        cfg: BehaviorBConfig,
        auto_live_raw: Optional[Dict[str, Any]] = None,
        water_account_ids: Optional[Iterable[str]] = None,
        rng: Optional[random.Random] = None,
    ) -> BehaviorBTopicSnapshot:
        live_id = (live_id or "").strip()
        if not live_id or not cfg.enabled:
            return BehaviorBTopicSnapshot(live_id=live_id, reason="behavior_b_disabled")

        auto_cfg = parse_auto_live_redis_config(auto_live_raw)
        payload = fetch_event_bus_topic_payload(live_id, auto_cfg)
        event = extract_topic_event_from_payload(payload)
        content = str(event.get("content") or "").strip()
        if not content:
            return BehaviorBTopicSnapshot(live_id=live_id, reason="no_host_topic_content")

        if not passes_host_content_filter(content, cfg):
            return BehaviorBTopicSnapshot(live_id=live_id, reason="host_content_filtered", content=content)

        trigger_key = topic_trigger_key(content, event)
        host_ts = _event_timestamp(event)
        water_ids = {str(x) for x in (water_account_ids or []) if x}
        now = time.time()
        state = self._topics.get(live_id)

        if state is None or state.trigger_key != trigger_key:
            r = rng or random
            window_sec = r.uniform(cfg.observation_window_sec_min, cfg.observation_window_sec_max)
            state = _HostTopicState(
                live_id=live_id,
                trigger_key=trigger_key,
                content=content,
                host_ts=host_ts,
                window_seconds=window_sec,
                window_end_at=host_ts + window_sec,
                redis_payload=dict(payload or {}),
            )
            self._topics[live_id] = state
            logger.info(
                "[调度决策][行为B] live_id=%s 新主播话题，观察窗口 %.1fs content=%r",
                live_id,
                window_sec,
                content[:80],
            )

        if not state.has_natural_reply:
            natural_count = count_natural_replies_since(
                live_id,
                state.host_ts,
                water_account_ids=water_ids,
                cfg=cfg,
                auto_cfg=auto_cfg,
            )
            if natural_count > 0:
                state.has_natural_reply = True
                logger.info(
                    "[调度决策][行为B] live_id=%s 观察窗口内检测到 %d 条自然用户响应",
                    live_id,
                    natural_count,
                )

        if now < state.window_end_at:
            remain = state.window_end_at - now
            return BehaviorBTopicSnapshot(
                live_id=live_id,
                ready=False,
                content=state.content,
                trigger_key=state.trigger_key,
                has_natural_reply=state.has_natural_reply,
                window_seconds=state.window_seconds,
                window_end_at=state.window_end_at,
                redis_payload=state.redis_payload,
                reason=f"observation_window_pending:{remain:.1f}s",
            )

        return BehaviorBTopicSnapshot(
            live_id=live_id,
            ready=True,
            content=state.content,
            trigger_key=state.trigger_key,
            has_natural_reply=state.has_natural_reply,
            window_seconds=state.window_seconds,
            window_end_at=state.window_end_at,
            redis_payload=state.redis_payload,
        )

    def account_already_responded(self, live_id: str, account_id: str, trigger_key: str) -> bool:
        state = self._topics.get(live_id)
        if state is None or state.trigger_key != trigger_key:
            return False
        return account_id in state.responded_accounts

    def mark_account_responded(self, live_id: str, account_id: str, trigger_key: str) -> None:
        state = self._topics.get(live_id)
        if state is None or state.trigger_key != trigger_key:
            return
        state.responded_accounts.add(account_id)
