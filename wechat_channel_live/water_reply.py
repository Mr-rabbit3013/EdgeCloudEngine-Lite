# -*- coding: utf-8 -*-
"""
水军弹幕生成 API（POST /api/v1/water/reply）。

- 入参来自工程侧 Redis ``auto_live:bus:events:{live_id}:topic``（可配置），不写死业务字段。
- 当前仅调用 **behavior_type=A**；B/C 枚举与映射已预留。
"""

from __future__ import annotations

import json
import logging
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from enum import Enum
from typing import Any, Dict, List, Optional

from wechat_channel_live.collector_auto_live_redis import (
    AutoLiveRoomRecord,
    auto_live_config_from_env,
    fetch_event_bus_topic_payload,
    fetch_live_rooms_from_redis,
    parse_auto_live_redis_config,
)
from wechat_channel_live.config import AutoLiveRedisConfig

logger = logging.getLogger(__name__)

DEFAULT_WATER_REPLY_URL = "http://192.168.105.240:8822/api/v1/water/reply"


class WaterBehaviorType(str, Enum):
    """水军行为类型（与 API behavior_type 对齐）。"""

    A = "A"  # 主动发起氛围 — 当前启用
    B = "B"  # 响应主播/弹幕话题 — 预留
    C = "C"  # 响应自然用户弹幕 — 预留


# scene / 调用方 -> API 字段（仅 A 走线上调用）
TRIGGER_BY_BEHAVIOR: Dict[WaterBehaviorType, str] = {
    WaterBehaviorType.A: "active_atmosphere",
    WaterBehaviorType.B: "host_topic_reply",
    WaterBehaviorType.C: "natural_comment_reply",
}

# 当前允许调 API 的行为（B/C 接入时在此追加）
ENABLED_WATER_BEHAVIORS: frozenset[WaterBehaviorType] = frozenset(
    {WaterBehaviorType.A, WaterBehaviorType.B, WaterBehaviorType.C}
)


@dataclass(frozen=True)
class WaterReplyConfig:
    api_url: str = DEFAULT_WATER_REPLY_URL
    timeout_sec: float = 15.0
    max_count: int = 1
    use_model: bool = True
    deadline_ms: int = 1500
    reply_mode: str = "comment_interaction"


def water_reply_config_from_auto_live(raw: Optional[Dict[str, Any]]) -> WaterReplyConfig:
    """从 ``scheduling_config.json`` → ``auto_live`` 段解析水军 API 配置。"""
    base = WaterReplyConfig()
    if not raw:
        return base
    kwargs: Dict[str, Any] = {}
    if raw.get("water_reply_url"):
        kwargs["api_url"] = str(raw["water_reply_url"]).strip()
    if raw.get("water_reply_timeout_sec") is not None:
        kwargs["timeout_sec"] = float(raw["water_reply_timeout_sec"])
    if raw.get("water_reply_max_count") is not None:
        kwargs["max_count"] = max(1, int(raw["water_reply_max_count"]))
    if "water_reply_use_model" in raw:
        kwargs["use_model"] = bool(raw["water_reply_use_model"])
    if raw.get("water_reply_deadline_ms") is not None:
        kwargs["deadline_ms"] = int(raw["water_reply_deadline_ms"])
    if raw.get("water_reply_mode"):
        kwargs["reply_mode"] = str(raw["water_reply_mode"])
    return WaterReplyConfig(**{**base.__dict__, **kwargs}) if kwargs else base


def call_water_reply_api(
    payload: Dict[str, Any],
    *,
    url: str = DEFAULT_WATER_REPLY_URL,
    timeout_sec: float = 15.0,
) -> Dict[str, Any]:
    """POST /api/v1/water/reply，返回 JSON 响应。"""
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=body,
        headers={"Content-Type": "application/json; charset=utf-8"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout_sec) as resp:
        raw = resp.read().decode("utf-8")
    data = json.loads(raw)
    if not isinstance(data, dict):
        raise ValueError("water/reply 响应必须是 JSON 对象")
    return data


def extract_reply_texts(response: Dict[str, Any], *, max_count: int = 1) -> List[str]:
    """从 API 出参 ``replies[].text`` 提取弹幕文案。"""
    if not response.get("ok"):
        return []
    replies = response.get("replies") or []
    texts: List[str] = []
    for item in replies:
        if not isinstance(item, dict):
            continue
        text = str(item.get("text") or "").strip()
        if text:
            texts.append(text)
        if len(texts) >= max(1, max_count):
            break
    return texts


def _room_record_for_live_id(
    live_id: str,
    auto_cfg: AutoLiveRedisConfig,
) -> Optional[AutoLiveRoomRecord]:
    for rec in fetch_live_rooms_from_redis(auto_cfg):
        if rec.live_id == live_id:
            return rec
    return None


def _merge_room_static_fields(body: Dict[str, Any], room: AutoLiveRoomRecord, live_id: str) -> None:
    """用 ``live_rooms`` hash 补全 API 建议字段（仅在 Redis payload 未提供时）。"""
    raw = room.raw or {}
    game = raw.get("game") if isinstance(raw.get("game"), dict) else {}
    anchor = raw.get("anchor") if isinstance(raw.get("anchor"), dict) else {}

    body.setdefault("live_id", live_id)
    body.setdefault("room_id", room.room_id or live_id)
    body.setdefault("game_name", room.game_name or room.live_description or live_id)
    body.setdefault("game_id", room.game_id or "")
    body.setdefault(
        "rule_profile_id",
        str(raw.get("rule_profile_id") or game.get("rule_profile_id") or game.get("profile_id") or ""),
    )
    body.setdefault(
        "anchor_profile_id",
        str(
            raw.get("anchor_profile_id")
            or anchor.get("anchor_profile_id")
            or anchor.get("profile_id")
            or ""
        ),
    )
    body.setdefault("anchor_profile_key", f"auto_live:{live_id}:anchor")
    body.setdefault("game_rule_key", f"auto_live:{live_id}:game_rule")


def apply_engineering_redis_payload(
    body: Dict[str, Any],
    redis_raw: Dict[str, Any],
    *,
    live_id: str,
) -> Dict[str, Any]:
    """
    将工程侧 Redis event/payload 映射为 API 入参（见接口文档「Redis Payload 兼容入参」）。

    payload.game_name -> game_name
    payload.data -> event
    等；未出现的字段保持 body 已有值或由直播间静态信息补全。
    """
    inner = redis_raw.get("payload") if isinstance(redis_raw.get("payload"), dict) else redis_raw
    if not isinstance(inner, dict):
        inner = redis_raw

    for key in (
        "live_id",
        "room_id",
        "game_name",
        "game_id",
        "rule_profile_id",
        "anchor_profile_id",
        "anchor_profile_key",
        "game_rule_key",
        "reply_mode",
        "max_count",
        "use_model",
        "deadline_ms",
        "observation",
        "context_window",
        "request_id",
        "trigger_id",
        "trigger_type",
        "behavior_type",
    ):
        if key in inner and inner[key] is not None:
            body[key] = inner[key]

    event_src = inner.get("data") or inner.get("event")
    if isinstance(event_src, dict):
        body["event"] = dict(event_src)

    # 保留原始 engineering payload 供服务端 context_source=redis
    body["payload"] = redis_raw
    body.setdefault("live_id", live_id)
    return body


def build_water_reply_request(
    behavior: WaterBehaviorType,
    *,
    live_id: str,
    account_id: str = "",
    redis_payload: Optional[Dict[str, Any]] = None,
    room_record: Optional[AutoLiveRoomRecord] = None,
    auto_cfg: Optional[AutoLiveRedisConfig] = None,
    water_cfg: Optional[WaterReplyConfig] = None,
    request_id: Optional[str] = None,
    trigger_id: Optional[str] = None,
    context_window: Optional[List[Dict[str, Any]]] = None,
    observation: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """
    组装 POST /api/v1/water/reply 请求体。

    ``redis_payload`` 默认从 ``auto_live:bus:events:{live_id}:topic`` 读取；
    调用方也可传入已取到的 payload，避免重复读 Redis。
    """
    if behavior not in ENABLED_WATER_BEHAVIORS:
        raise ValueError(f"behavior {behavior.value} 暂未接入 API，当前仅支持: {[b.value for b in ENABLED_WATER_BEHAVIORS]}")

    auto_cfg = auto_live_config_from_env(auto_cfg or AutoLiveRedisConfig())
    water_cfg = water_cfg or WaterReplyConfig()
    live_id = (live_id or "").strip()
    if not live_id:
        raise ValueError("live_id 不能为空")

    if redis_payload is None:
        redis_payload = fetch_event_bus_topic_payload(live_id, auto_cfg)

    body: Dict[str, Any] = {
        "reply_mode": water_cfg.reply_mode,
        "max_count": water_cfg.max_count,
        "use_model": water_cfg.use_model,
        "deadline_ms": water_cfg.deadline_ms,
        "behavior_type": behavior.value,
        "trigger_type": TRIGGER_BY_BEHAVIOR[behavior],
    }

    ts = int(time.time() * 1000)
    body["request_id"] = request_id or f"water_{live_id}_{account_id or 'sys'}_{ts}"
    body["trigger_id"] = trigger_id or body["request_id"]

    if isinstance(redis_payload, dict) and redis_payload:
        apply_engineering_redis_payload(body, redis_payload, live_id=live_id)
    else:
        logger.warning("[water_reply] live_id=%s 无 Redis topic payload，仅使用直播间静态字段", live_id)
        body["payload"] = {}

    if room_record is None:
        room_record = _room_record_for_live_id(live_id, auto_cfg)
    if room_record is not None:
        _merge_room_static_fields(body, room_record, live_id)

    body.setdefault("live_id", live_id)
    body.setdefault("anchor_profile_key", f"auto_live:{live_id}:anchor")
    body.setdefault("game_rule_key", f"auto_live:{live_id}:game_rule")

    # A：主动氛围，允许 event.content 为空
    event = body.get("event")
    if not isinstance(event, dict):
        event = {}
        body["event"] = event
    if behavior == WaterBehaviorType.A:
        event.setdefault("event_type", event.get("event_type") or "topic")
        if "content" not in event:
            event["content"] = ""
    elif behavior == WaterBehaviorType.B:
        content = str(event.get("content") or "").strip()
        if not content:
            raise ValueError("behavior B 需要 Redis topic payload 中 event.content 非空")
        event.setdefault("event_type", event.get("event_type") or "topic")
        if observation is not None:
            body["observation"] = observation
        else:
            body.setdefault(
                "observation",
                {"has_natural_reply": False, "natural_reply_count": 0, "window_seconds": 12},
            )
    elif behavior == WaterBehaviorType.C:
        content = str(event.get("content") or event.get("text") or "").strip()
        if not content:
            raise ValueError("behavior C 需要 Redis comment payload 中 event.content 非空")
        event["content"] = content
        event.setdefault("event_type", event.get("event_type") or "comment")
    # C：沿用 redis/event 中的 content（已在上方校验）

    if context_window is not None:
        body["context_window"] = context_window
    elif not isinstance(body.get("context_window"), list):
        body["context_window"] = []

    # 行为字段以本次调用为准（覆盖 payload 内可能存在的 B/C）
    body["behavior_type"] = behavior.value
    body["trigger_type"] = TRIGGER_BY_BEHAVIOR[behavior]

    return body


def request_water_reply(
    behavior: WaterBehaviorType,
    *,
    live_id: str,
    account_id: str = "",
    auto_live_raw: Optional[Dict[str, Any]] = None,
    request_id: Optional[str] = None,
    trigger_id: Optional[str] = None,
    redis_payload: Optional[Dict[str, Any]] = None,
    observation: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """读 Redis payload → 组装入参 → 调 API → 返回原始响应。"""
    auto_cfg = parse_auto_live_redis_config(auto_live_raw)
    water_cfg = water_reply_config_from_auto_live(auto_live_raw)

    payload = build_water_reply_request(
        behavior,
        live_id=live_id,
        account_id=account_id,
        redis_payload=redis_payload,
        auto_cfg=auto_cfg,
        water_cfg=water_cfg,
        request_id=request_id,
        trigger_id=trigger_id,
        observation=observation,
    )
    logger.info(
        "[water_reply] POST behavior=%s live_id=%s account=%s trigger=%s",
        behavior.value,
        live_id,
        account_id,
        payload.get("trigger_id"),
    )
    from wechat_channel_live.timeline_daily import note_water_api_called

    note_water_api_called(scene=f"water_{behavior.value}")
    response = call_water_reply_api(
        payload,
        url=water_cfg.api_url,
        timeout_sec=water_cfg.timeout_sec,
    )
    return response


def resolve_water_reply_text(
    behavior: WaterBehaviorType,
    *,
    live_id: str,
    account_id: str = "",
    auto_live_raw: Optional[Dict[str, Any]] = None,
    redis_payload: Optional[Dict[str, Any]] = None,
    observation: Optional[Dict[str, Any]] = None,
) -> tuple[Optional[str], str]:
    """
    调水军 API 取一条弹幕文案。

    返回 ``(text, tag)``；失败或未启用行为时 ``(None, reason)``。
    """
    if behavior not in ENABLED_WATER_BEHAVIORS:
        return None, f"behavior_{behavior.value}_not_enabled"

    try:
        response = request_water_reply(
            behavior,
            live_id=live_id,
            account_id=account_id,
            auto_live_raw=auto_live_raw,
            redis_payload=redis_payload,
            observation=observation,
        )
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, ValueError) as e:
        logger.warning("[water_reply] API 失败 live_id=%s: %s", live_id, e)
        return None, "water_api_error"

    water_cfg = water_reply_config_from_auto_live(auto_live_raw)
    texts = extract_reply_texts(response, max_count=water_cfg.max_count)
    if not texts:
        err = response.get("error") if isinstance(response.get("error"), dict) else {}
        logger.warning(
            "[water_reply] 无可用 replies live_id=%s ok=%s error=%s",
            live_id,
            response.get("ok"),
            err,
        )
        return None, "water_api_empty"

    intent = str(response.get("intent") or "")
    meta = response.get("meta") if isinstance(response.get("meta"), dict) else {}
    tag = f"water_{behavior.value}:{intent or meta.get('trigger_type') or 'reply'}"
    from wechat_channel_live.timeline_daily import note_water_api_result

    note_water_api_result(response, text=texts[0], tag=tag)
    return texts[0], tag
