# -*- coding: utf-8 -*-
"""行为 C：自然用户弹幕触发（无观察窗口）。"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any, Dict, Iterable, Optional, Set

from wechat_channel_live.behavior_b_topic import (
    extract_topic_event_from_payload,
    is_natural_comment_event,
    topic_trigger_key,
)
from wechat_channel_live.collector_auto_live_redis import (
    fetch_event_bus_comment_payload,
    parse_auto_live_redis_config,
)
from wechat_channel_live.config import BehaviorCConfig

logger = logging.getLogger(__name__)


@dataclass
class BehaviorCCommentSnapshot:
    """某直播间当前待响应的自然用户弹幕（供行为 C 决策）。"""

    live_id: str
    ready: bool = False
    content: str = ""
    trigger_key: str = ""
    redis_payload: Dict[str, Any] = field(default_factory=dict)
    reason: str = ""


@dataclass
class _NaturalCommentState:
    live_id: str
    trigger_key: str
    content: str
    redis_payload: Dict[str, Any] = field(default_factory=dict)
    responded_accounts: Set[str] = field(default_factory=set)


def extract_natural_comment_content(redis_payload: Optional[Dict[str, Any]]) -> str:
    event = extract_topic_event_from_payload(redis_payload)
    return str(event.get("content") or event.get("text") or "").strip()


def passes_natural_comment_filter(content: str, cfg: BehaviorCConfig) -> bool:
    text = (content or "").strip()
    if len(text) < max(1, cfg.min_comment_content_length):
        return False
    lowered = text.lower()
    for blocked in cfg.blocked_content_substrings:
        if blocked and blocked.lower() in lowered:
            return False
    return True


class BehaviorCCommentStore:
    """进程内按直播间跟踪最新自然用户弹幕（立即触发，无观察窗口）。"""

    def __init__(self) -> None:
        self._comments: Dict[str, _NaturalCommentState] = {}

    def evaluate(
        self,
        live_id: str,
        *,
        cfg: BehaviorCConfig,
        auto_live_raw: Optional[Dict[str, Any]] = None,
        water_account_ids: Optional[Iterable[str]] = None,
    ) -> BehaviorCCommentSnapshot:
        live_id = (live_id or "").strip()
        if not live_id or not cfg.enabled:
            return BehaviorCCommentSnapshot(live_id=live_id, reason="behavior_c_disabled")

        auto_cfg = parse_auto_live_redis_config(auto_live_raw)
        payload = fetch_event_bus_comment_payload(live_id, auto_cfg)
        event = extract_topic_event_from_payload(payload)
        if not str(event.get("event_type") or event.get("type") or "").strip():
            event = dict(event)
            event.setdefault("event_type", "comment")
        content = extract_natural_comment_content(payload)
        if not content:
            return BehaviorCCommentSnapshot(live_id=live_id, reason="no_natural_comment_content")

        water_ids = {str(x) for x in (water_account_ids or []) if x}
        if not is_natural_comment_event(event, water_account_ids=water_ids, cfg=cfg):
            return BehaviorCCommentSnapshot(
                live_id=live_id,
                reason="not_natural_comment",
                content=content,
            )

        if not passes_natural_comment_filter(content, cfg):
            return BehaviorCCommentSnapshot(
                live_id=live_id,
                reason="natural_comment_filtered",
                content=content,
            )

        trigger_key = topic_trigger_key(content, event)
        state = self._comments.get(live_id)
        if state is None or state.trigger_key != trigger_key:
            state = _NaturalCommentState(
                live_id=live_id,
                trigger_key=trigger_key,
                content=content,
                redis_payload=dict(payload or {}),
            )
            self._comments[live_id] = state
            logger.info(
                "[调度决策][行为C] live_id=%s 新自然用户弹幕 content=%r",
                live_id,
                content[:80],
            )

        return BehaviorCCommentSnapshot(
            live_id=live_id,
            ready=True,
            content=state.content,
            trigger_key=state.trigger_key,
            redis_payload=state.redis_payload,
        )

    def account_already_responded(self, live_id: str, account_id: str, trigger_key: str) -> bool:
        state = self._comments.get(live_id)
        if state is None or state.trigger_key != trigger_key:
            return False
        return account_id in state.responded_accounts

    def mark_account_responded(self, live_id: str, account_id: str, trigger_key: str) -> None:
        state = self._comments.get(live_id)
        if state is None or state.trigger_key != trigger_key:
            return
        state.responded_accounts.add(account_id)
