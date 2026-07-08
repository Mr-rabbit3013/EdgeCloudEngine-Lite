# -*- coding: utf-8 -*-
"""行为 B 单元测试。"""

from __future__ import annotations

import time
import unittest
from unittest.mock import patch

from wechat_channel_live.behavior_b import BehaviorBEngine, resolve_effective_participation_prob
from wechat_channel_live.behavior_b_topic import (
    BehaviorBTopicStore,
    extract_host_content,
    passes_host_content_filter,
)
from wechat_channel_live.config import BehaviorBConfig
from wechat_channel_live.models import AccountHealth, AccountRuntimeSnapshot, BehaviorAContext, LiveRoomRuntimeSnapshot


class BehaviorBTests(unittest.TestCase):
    def test_extract_host_content_from_payload(self) -> None:
        payload = {"payload": {"data": {"content": "今天我们来聊聊新版本", "event_type": "topic"}}}
        self.assertEqual(extract_host_content(payload), "今天我们来聊聊新版本")

    def test_natural_reply_halves_participation_prob(self) -> None:
        cfg = BehaviorBConfig(natural_reply_prob_factor=0.5)
        p = resolve_effective_participation_prob(80.0, True, cfg=cfg, participation_cfg=None, participation_prob=0.8)
        self.assertAlmostEqual(p, 0.4)

    def test_topic_not_ready_before_observation_window(self) -> None:
        cfg = BehaviorBConfig(
            enabled=True,
            observation_window_sec_min=10,
            observation_window_sec_max=10,
        )
        store = BehaviorBTopicStore()
        payload = {
            "payload": {
                "data": {
                    "content": "主播话题测试",
                    "event_type": "topic",
                    "ts": time.time(),
                }
            }
        }
        with patch(
            "wechat_channel_live.behavior_b_topic.fetch_event_bus_topic_payload",
            return_value=payload,
        ):
            with patch(
                "wechat_channel_live.behavior_b_topic.count_natural_replies_since",
                return_value=0,
            ):
                snap = store.evaluate("live_1", cfg=cfg, auto_live_raw={"enabled": False})
        self.assertFalse(snap.ready)
        self.assertIn("observation_window_pending", snap.reason)

    def test_behavior_b_plan_after_window_without_natural_reply(self) -> None:
        cfg = BehaviorBConfig(enabled=True, observation_window_sec_min=1, observation_window_sec_max=1)
        store = BehaviorBTopicStore()
        host_ts = time.time() - 5
        payload = {
            "payload": {
                "data": {
                    "content": "大家有什么问题吗",
                    "event_type": "topic",
                    "ts": host_ts,
                    "trigger_id": "t1",
                }
            }
        }
        with patch(
            "wechat_channel_live.behavior_b_topic.fetch_event_bus_topic_payload",
            return_value=payload,
        ):
            with patch(
                "wechat_channel_live.behavior_b_topic.count_natural_replies_since",
                return_value=0,
            ):
                topic = store.evaluate("live_1", cfg=cfg, auto_live_raw={"enabled": False})
        self.assertTrue(topic.ready)

        ctx = BehaviorAContext(
            room=LiveRoomRuntimeSnapshot(room_id="live_1", demand_score=80.0),
            account=AccountRuntimeSnapshot(
                account_id="wx_001",
                active_room_id="live_1",
                health=AccountHealth.NORMAL,
            ),
        )
        engine = BehaviorBEngine(cfg)
        with patch(
            "wechat_channel_live.behavior_b.resolve_live_comment",
            return_value=type("R", (), {"skip": False, "text": "确实挺有意思的", "tag": "water_B"})(),
        ):
            plan = engine.maybe_plan(
                ctx,
                topic=topic,
                skip_participation_roll=True,
                participation_prob=1.0,
            )
        self.assertEqual(plan.action.value, "text_comment")
        self.assertEqual(plan.text, "确实挺有意思的")

    def test_content_filter_blocks_empty(self) -> None:
        cfg = BehaviorBConfig(min_host_content_length= 3)
        self.assertFalse(passes_host_content_filter("ab", cfg))
        self.assertTrue(passes_host_content_filter("abc", cfg))


if __name__ == "__main__":
    unittest.main()
