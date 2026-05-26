# -*- coding: utf-8 -*-
"""
测试水军回复 API（不启动 Appium / 真机）。

用法（在仓库根 EdgeCloudEngine-Lite 下）::

    python wechat_channel_live/test.py
    python wechat_channel_live/test.py --from-config
    python wechat_channel_live/test.py --from-config --live-id 2042915268218900624
    python wechat_channel_live/test.py --behavior B   # 仅组装入参，B/C 暂未接入线上
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
import urllib.error
from pathlib import Path
from typing import Any, Dict, Optional

_REPO_ROOT = Path(__file__).resolve().parents[1]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from wechat_channel_live.log_setup import setup_logging
from wechat_channel_live.water_reply import (
    ENABLED_WATER_BEHAVIORS,
    WaterBehaviorType,
    build_water_reply_request,
    call_water_reply_api,
    extract_reply_texts,
    request_water_reply,
    water_reply_config_from_auto_live,
)

logger = logging.getLogger(__name__)


def build_payload_from_redis(
    *,
    live_id: Optional[str] = None,
    behavior: str = "A",
    account_id: str = "test_account",
) -> Dict[str, Any]:
    """从 scheduling_config + Redis topic payload 组装 API 入参（无硬编码业务字段）。"""
    from wechat_channel_live.collector_auto_live_redis import (
        fetch_event_bus_topic_payload,
        fetch_live_rooms_from_redis,
        parse_auto_live_redis_config,
    )
    from wechat_channel_live.scheduling_config import load_scheduling_config

    cfg = load_scheduling_config()
    auto_raw = cfg.auto_live or {}
    auto_cfg = parse_auto_live_redis_config(auto_raw)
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

    btype = WaterBehaviorType(behavior.upper())
    redis_payload = fetch_event_bus_topic_payload(room.live_id, auto_cfg)
    return build_water_reply_request(
        btype,
        live_id=room.live_id,
        account_id=account_id,
        redis_payload=redis_payload,
        room_record=room,
        auto_cfg=auto_cfg,
        water_cfg=water_reply_config_from_auto_live(auto_raw),
    )


def print_response(response: Dict[str, Any]) -> None:
    ok = response.get("ok")
    intent = response.get("intent")
    replies = response.get("replies") or []
    print(
        f"ok={ok} intent={intent} latency_ms={response.get('latency_ms')} "
        f"model_api_latency_ms={response.get('model_api_latency_ms')}"
    )
    for i, item in enumerate(replies):
        if isinstance(item, dict):
            print(f"  replies[{i}].text = {item.get('text')}")
    print(json.dumps(response, ensure_ascii=False, indent=2))


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="测试 POST /api/v1/water/reply")
    parser.add_argument("--from-config", action="store_true", help="从 Redis topic + 在线直播间组装入参")
    parser.add_argument("--live-id", default="", help="指定 live_id")
    parser.add_argument(
        "--behavior",
        default="A",
        choices=["A", "B", "C"],
        help="behavior_type（仅 A 会真正请求 API）",
    )
    parser.add_argument("--dry-run", action="store_true", help="只打印入参，不请求 API")
    parser.add_argument("--timeout", type=float, default=0, help="覆盖 HTTP 超时（秒），0=用配置")
    args = parser.parse_args(argv)

    setup_logging()

    from wechat_channel_live.scheduling_config import load_scheduling_config

    auto_raw = load_scheduling_config().auto_live or {}
    water_cfg = water_reply_config_from_auto_live(auto_raw)
    if args.timeout > 0:
        from dataclasses import replace

        water_cfg = replace(water_cfg, timeout_sec=args.timeout)

    if args.from_config:
        payload = build_payload_from_redis(
            live_id=args.live_id.strip() or None,
            behavior=args.behavior,
        )
    else:
        payload = build_payload_from_redis(live_id=args.live_id.strip() or None, behavior="A")

    logger.info("请求 URL: %s", water_cfg.api_url)
    logger.info("请求体: %s", json.dumps(payload, ensure_ascii=False))

    if args.dry_run:
        return 0

    btype = WaterBehaviorType(args.behavior.upper())
    if btype not in ENABLED_WATER_BEHAVIORS:
        print(f"behavior {args.behavior} 暂未接入 API，仅展示入参（见 --dry-run）")
        return 0

    try:
        response = call_water_reply_api(
            payload,
            url=water_cfg.api_url,
            timeout_sec=water_cfg.timeout_sec,
        )
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, ValueError) as e:
        logger.error("请求失败: %s", e)
        return 1

    texts = extract_reply_texts(response)
    if texts:
        print(f"首条弹幕: {texts[0]}")
    print_response(response)
    return 0 if response.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
