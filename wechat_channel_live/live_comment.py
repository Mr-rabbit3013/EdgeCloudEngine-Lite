# -*- coding: utf-8 -*-
"""
直播间弹幕文案 — 全项目唯一入口 ``resolve_live_comment``。

弹幕来源：POST /api/v1/water/reply（behavior_type=A，入参来自 Redis topic payload）。
本地话术池仅在 API 失败时兜底。

设计（伪代码）
--------------

    function resolve_live_comment(request) -> LiveCommentResult:
        behavior = scene_to_behavior(request.scene)   # 当前仅 A；B/C 预留
        redis_payload = read(auto_live:bus:events:{live_id}:topic)
        body = map_redis_payload_to_api(redis_payload, behavior, live_id, account_id)
        response = POST(water/reply, body)
        text = first(response.replies[].text)
        if text: return LiveCommentResult(text=text)
        return fallback_local_pool(request)   # API 不可用时的兜底

    set_live_comment_resolver(custom_fn)  # 可覆盖整条链路
"""

from __future__ import annotations

import logging
import random
from dataclasses import dataclass
from enum import Enum
from typing import Callable, Dict, List, Optional, Protocol, Tuple

from wechat_channel_live.dedup import PhraseCooldownBook
from wechat_channel_live.water_reply import (
    ENABLED_WATER_BEHAVIORS,
    WaterBehaviorType,
    resolve_water_reply_text,
)

logger = logging.getLogger(__name__)

# 本地兜底话术池（仅 API 失败时使用）
_FALLBACK_LINES: Tuple[str, ...] = (
    "刚进来围观下",
    "第一次看，挺有意思的",
    "主播晚上好",
    "路过学习下",
)

# 兼容旧 import（发弹幕仍应走 resolve_live_comment）
GAME_ENTRY_QUESTIONS: Tuple[str, ...] = ("刚进来，主播在讲什么？", "第一次看，求科普")
GAME_GENERAL_TOPICS: Tuple[str, ...] = ("挺有意思的", "路过学习下")
ANCHOR_GENERAL: Tuple[str, ...] = ("主播晚上好", "支持一下")


class LiveCommentScene(str, Enum):
    """弹幕使用场景。"""

    ON_ENTER_ROOM = "on_enter_room"
    BEHAVIOR_A_TEXT = "behavior_a_text"
    # 预留（对接 water behavior B/C）
    HOST_TOPIC_REPLY = "host_topic_reply"
    NATURAL_COMMENT_REPLY = "natural_comment_reply"


# 场景 -> 水军行为（B/C 接入时扩展此表）
_SCENE_TO_BEHAVIOR: Dict[LiveCommentScene, WaterBehaviorType] = {
    LiveCommentScene.ON_ENTER_ROOM: WaterBehaviorType.A,
    LiveCommentScene.BEHAVIOR_A_TEXT: WaterBehaviorType.A,
    LiveCommentScene.HOST_TOPIC_REPLY: WaterBehaviorType.B,
    LiveCommentScene.NATURAL_COMMENT_REPLY: WaterBehaviorType.C,
}


@dataclass(frozen=True)
class LiveCommentRequest:
    scene: LiveCommentScene
    room_id: str
    account_id: str
    live_id: str = ""
    room_name: str = ""
    demand_score: float = 0.0
    room_enter_count: int = 0
    phrase_tag_hint: str = ""
    auto_live_raw: Optional[Dict] = None
    topic_content: str = ""
    observation: Optional[Dict] = None
    redis_payload: Optional[Dict] = None


@dataclass(frozen=True)
class LiveCommentResult:
    text: str = ""
    tag: str = ""
    skip: bool = False


class LiveCommentResolver(Protocol):
    def __call__(self, req: LiveCommentRequest) -> LiveCommentResult: ...


_custom_resolver: Optional[LiveCommentResolver] = None


def set_live_comment_resolver(resolver: Optional[LiveCommentResolver]) -> None:
    """注册全局文案解析器；传 ``None`` 恢复内置默认实现。"""
    global _custom_resolver
    _custom_resolver = resolver


def scene_to_water_behavior(scene: LiveCommentScene) -> Optional[WaterBehaviorType]:
    """场景映射水军行为类型；未接入的行为返回 ``None``。"""
    behavior = _SCENE_TO_BEHAVIOR.get(scene)
    if behavior is None or behavior not in ENABLED_WATER_BEHAVIORS:
        return None
    return behavior


def _load_auto_live_raw(req: LiveCommentRequest) -> Optional[Dict]:
    if req.auto_live_raw is not None:
        return req.auto_live_raw
    try:
        from wechat_channel_live.scheduling_config import load_scheduling_config

        return load_scheduling_config().auto_live or {}
    except Exception as e:
        logger.debug("[live_comment] 加载 scheduling_config 失败: %s", e)
        return None


def _fallback_local(
    req: LiveCommentRequest,
    *,
    phrase_book: Optional[PhraseCooldownBook],
    rng: random.Random,
) -> LiveCommentResult:
    pool = list(_FALLBACK_LINES)
    if phrase_book is not None:
        text, _ = phrase_book.pick_first_available(req.room_id, pool, rng=rng)
    else:
        text = rng.choice(pool) if pool else None
    if not text:
        return LiveCommentResult(skip=True, tag="local_fallback_exhausted")
    return LiveCommentResult(text=text, tag="local_fallback")


def _default_resolve(
    req: LiveCommentRequest,
    *,
    phrase_book: Optional[PhraseCooldownBook] = None,
    rng: Optional[random.Random] = None,
) -> LiveCommentResult:
    r = rng or random.Random()
    live_id = (req.live_id or req.room_id or "").strip()
    if not live_id:
        logger.warning("[live_comment] 缺少 live_id/room_id，跳过")
        return LiveCommentResult(skip=True, tag="missing_live_id")

    behavior = scene_to_water_behavior(req.scene)
    if behavior is not None:
        auto_live_raw = _load_auto_live_raw(req)
        text, tag = resolve_water_reply_text(
            behavior,
            live_id=live_id,
            account_id=req.account_id,
            auto_live_raw=auto_live_raw,
            redis_payload=req.redis_payload,
            observation=req.observation,
        )
        if text:
            if phrase_book is not None:
                phrase_book.mark_used(req.room_id, text)
            return LiveCommentResult(text=text, tag=tag)

        logger.info(
            "[live_comment] water API 无文案 scene=%s live_id=%s tag=%s",
            req.scene.value,
            live_id,
            tag,
        )
        if behavior in (WaterBehaviorType.B, WaterBehaviorType.C):
            return LiveCommentResult(
                skip=True,
                tag=tag or f"{behavior.value.lower()}_reply_empty",
            )

    return _fallback_local(req, phrase_book=phrase_book, rng=r)


def resolve_live_comment(
    req: LiveCommentRequest,
    *,
    phrase_book: Optional[PhraseCooldownBook] = None,
    rng: Optional[random.Random] = None,
) -> LiveCommentResult:
    """
    解析一条待发弹幕文案。全项目发评/进房发言均应调用此函数。
    """
    if _custom_resolver is not None:
        return _custom_resolver(req)
    return _default_resolve(req, phrase_book=phrase_book, rng=rng)
