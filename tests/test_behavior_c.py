# -*- coding: utf-8 -*-
"""行为 C 单元测试。"""

from __future__ import annotations

import unittest
from unittest.mock import patch

from wechat_channel_live.behavior_c import BehaviorCEngine
from wechat_channel_live.behavior_c_comment import (
    BehaviorCCommentStore,
    extract_natural_comment_content,
    passes_natural_comment_filter,
)
from wechat_channel_live.config import BehaviorCConfig
from wechat_channel_live.models import AccountHealth, AccountRuntimeSnapshot, BehaviorAContext, LiveRoomRuntimeSnapshot


class BehaviorCTests(unittest.TestCase):
    def test_extract_natural_comment_content(self) -> None:
        payload = {"payload": {"data": {"content": "这游戏怎么玩啊", "event_type": "comment"}}}
        self.assertEqual(extract_natural_comment_content(payload), "这游戏怎么玩啊")

    def test_immediate_ready_without_observation_window(self) -> None:
        cfg = BehaviorCConfig(enabled=True)
        store = BehaviorCCommentStore()
        payload = {
            "payload": {
                "data": {
                    "content": "有人一起吗",
                    "event_type": "comment",
                    "is_natural": True,
                    "trigger_id": "c1",
                }
            }
        }
        with patch(
            "wechat_channel_live.behavior_c_comment.fetch_event_bus_comment_payload",
            return_value=payload,
        ):
            snap = store.evaluate("live_1", cfg=cfg, auto_live_raw={"enabled": False})
        self.assertTrue(snap.ready)
        self.assertEqual(snap.content, "有人一起吗")

    def test_behavior_c_plan_uses_water_api(self) -> None:
        cfg = BehaviorCConfig(enabled=True)
        store = BehaviorCCommentStore()
        payload = {
            "payload": {
                "data": {
                    "content": "主播好厉害",
                    "event_type": "comment",
                    "is_natural": True,
                    "trigger_id": "c2",
                }
            }
        }
        with patch(
            "wechat_channel_live.behavior_c_comment.fetch_event_bus_comment_payload",
            return_value=payload,
        ):
            comment = store.evaluate("live_1", cfg=cfg, auto_live_raw={"enabled": False})

        ctx = BehaviorAContext(
            room=LiveRoomRuntimeSnapshot(room_id="live_1", demand_score=80.0),
            account=AccountRuntimeSnapshot(
                account_id="wx_001",
                active_room_id="live_1",
                health=AccountHealth.NORMAL,
            ),
        )
        engine = BehaviorCEngine(cfg)
        with patch(
            "wechat_channel_live.behavior_c.resolve_live_comment",
            return_value=type("R", (), {"skip": False, "text": "是啊挺强的", "tag": "water_C"})(),
        ):
            plan = engine.maybe_plan(
                ctx,
                comment=comment,
                participation_prob=1.0,
            )
        self.assertEqual(plan.action.value, "text_comment")
        self.assertEqual(plan.text, "是啊挺强的")

    def test_content_filter(self) -> None:
        cfg = BehaviorCConfig(min_comment_content_length=2)
        self.assertFalse(passes_natural_comment_filter("a", cfg))
        self.assertTrue(passes_natural_comment_filter("ab", cfg))


if __name__ == "__main__":
    unittest.main()
