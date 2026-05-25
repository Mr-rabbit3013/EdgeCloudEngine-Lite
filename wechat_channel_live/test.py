# -*- coding: utf-8 -*-
"""
测试水军回复 API（不启动 Appium / 真机）。

用法（在仓库根 EdgeCloudEngine-Lite 下）::

    python wechat_channel_live/test.py
    python wechat_channel_live/test.py --event-content "这是什么游戏"
    python wechat_channel_live/test.py --from-config
    python wechat_channel_live/test.py --from-config --live-id 2042915268218900624
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Dict, Optional

_REPO_ROOT = Path(__file__).resolve().parents[1]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from wechat_channel_live.log_setup import setup_logging

logger = logging.getLogger(__name__)

DEFAULT_API_URL = "http://192.168.58.23:8790/api/v1/water/reply"

DEFAULT_PAYLOAD: Dict[str, Any] = {
    "live_id": "2042914804853182601",
    "room_id": "007",
    "game_name": "宜兴麻将",
    "game_id": "mahjong",
    "rule_profile_id": "yixing_mahjong",
    "anchor_profile_id": "host_majiang_mianmian",
    "anchor_profile_key": "auto_live:2042914804853182601:anchor",
    "game_rule_key": "auto_live:2042914804853182601:game_rule",
    "reply_mode": "comment_interaction",
    "max_count": 1,
    "use_model": True,
    "deadline_ms": 1500,
    "event": {
        "event_id": "flat_001",
        "event_type": "comment",
        "user_id": "u001",
        "user_name": "新来的牌友",
        "content": "这是什么游戏",
        "raw_data": {},
    },
}


def call_water_reply_api(
    payload: Dict[str, Any],
    *,
    url: str = DEFAULT_API_URL,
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
        raise ValueError("API 响应必须是 JSON 对象")
    return data


def build_payload_from_redis(
    *,
    live_id: Optional[str] = None,
    event_content: str = "这是什么游戏",
    event_user_name: str = "新来的牌友",
    max_count: int = 1,
    use_model: bool = True,
    deadline_ms: int = 1500,
) -> Dict[str, Any]:
    """从 scheduling_config.json + Redis 在线直播间组装请求体。"""
    from wechat_channel_live.collector_auto_live_redis import (
        fetch_live_rooms_from_redis,
        parse_auto_live_redis_config,
    )
    from wechat_channel_live.scheduling_config import load_scheduling_config

    cfg = load_scheduling_config()
    auto_cfg = parse_auto_live_redis_config(cfg.auto_live or None)
    rooms = fetch_live_rooms_from_redis(auto_cfg)
    if not rooms:
        raise RuntimeError("Redis 无在线直播间")

    room = None
    if live_id:
        room = next((r for r in rooms if r.live_id == live_id), None)
        if room is None:
            raise RuntimeError(f"未找到 live_id={live_id}")
    else:
        room = rooms[0]

    raw = room.raw or {}
    game = raw.get("game") if isinstance(raw.get("game"), dict) else {}
    anchor = raw.get("anchor") if isinstance(raw.get("anchor"), dict) else {}
    rule_profile_id = str(
        raw.get("rule_profile_id")
        or game.get("rule_profile_id")
        or game.get("profile_id")
        or "yixing_mahjong"
    )
    anchor_profile_id = str(
        raw.get("anchor_profile_id")
        or anchor.get("anchor_profile_id")
        or anchor.get("profile_id")
        or "host_majiang_mianmian"
    )

    return {
        "live_id": room.live_id,
        "room_id": room.room_id,
        "game_name": room.game_name or room.live_description or room.live_id,
        "game_id": room.game_id or "mahjong",
        "rule_profile_id": rule_profile_id,
        "anchor_profile_id": anchor_profile_id,
        "anchor_profile_key": f"auto_live:{room.live_id}:anchor",
        "game_rule_key": f"auto_live:{room.live_id}:game_rule",
        "reply_mode": "comment_interaction",
        "max_count": max_count,
        "use_model": use_model,
        "deadline_ms": deadline_ms,
        "event": {
            "event_id": f"test_{int(time.time() * 1000)}",
            "event_type": "comment",
            "user_id": "u001",
            "user_name": event_user_name,
            "content": event_content,
            "raw_data": {},
        },
    }


def print_response(response: Dict[str, Any]) -> None:
    ok = response.get("ok")
    intent = response.get("intent")
    replies = response.get("replies") or []
    print(f"ok={ok} intent={intent} latency_ms={response.get('latency_ms')} "
          f"model_api_latency_ms={response.get('model_api_latency_ms')}")
    for i, item in enumerate(replies):
        if isinstance(item, dict):
            print(f"  replies[{i}].text = {item.get('text')}")
    print(json.dumps(response, ensure_ascii=False, indent=2))


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="测试 POST /api/v1/water/reply")
    parser.add_argument("--url", default=DEFAULT_API_URL, help="API 完整 URL")
    parser.add_argument("--from-config", action="store_true", help="从 Redis 在线直播间组装入参")
    parser.add_argument("--live-id", default="", help="配合 --from-config 指定 live_id")
    parser.add_argument("--event-content", default="", help="覆盖 event.content")
    parser.add_argument("--timeout", type=float, default=15.0, help="HTTP 超时秒数")
    args = parser.parse_args(argv)

    setup_logging()

    if args.from_config:
        payload = build_payload_from_redis(
            live_id=args.live_id.strip() or None,
            event_content=args.event_content or "这是什么游戏",
        )
    else:
        payload = json.loads(json.dumps(DEFAULT_PAYLOAD))
        if args.event_content:
            payload["event"]["content"] = args.event_content

    logger.info("请求 URL: %s", args.url)
    logger.info("请求体: %s", json.dumps(payload, ensure_ascii=False))

    try:
        response = call_water_reply_api(payload, url=args.url, timeout_sec=args.timeout)
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, ValueError) as e:
        logger.error("请求失败: %s", e)
        return 1

    print_response(response)
    return 0 if response.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
