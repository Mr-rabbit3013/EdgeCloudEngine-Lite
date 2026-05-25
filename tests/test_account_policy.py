# -*- coding: utf-8 -*-
"""账号策略 enforcement 单元测试。"""

from __future__ import annotations

import time
import unittest

from wechat_channel_live.account_pool import AccountPool
from wechat_channel_live.account_policy_enforcement import (
    check_session_release_reason,
    record_successful_message,
    run_pre_cycle_session_releases,
)
from wechat_channel_live.config import AccountPolicyConfig, BehaviorAConfig
from wechat_channel_live.config import parse_account_policy_config
from wechat_channel_live.models import AccountHealth, AccountRuntimeSnapshot, BehaviorAContext, LiveRoomRuntimeSnapshot
from wechat_channel_live.triggers import preconditions_proactive_a


class AccountPolicyTests(unittest.TestCase):
    def _pool_with_account(self, **kwargs) -> AccountPool:
        snap = AccountRuntimeSnapshot(account_id="acc_1", **kwargs)
        pool = AccountPool()
        pool.upsert(snap)
        return pool

    def test_parse_account_policy_config(self) -> None:
        policy = parse_account_policy_config(
            {
                "max_presence_minutes": 20,
                "max_messages_per_session": 3,
                "max_messages_per_day": 50,
                "cooldown_after_exit_minutes": 5,
                "min_gap_between_messages_minutes": 2.0,
            }
        )
        self.assertEqual(policy.max_presence_minutes, 20)
        self.assertEqual(policy.max_messages_per_session, 3)
        self.assertEqual(policy.max_messages_per_day, 50)

    def test_daily_cap_blocks_available_for_assign(self) -> None:
        pool = self._pool_with_account(messages_today=80, daily_message_cap=80)
        self.assertEqual(len(pool.available_for_assign()), 0)

    def test_pre_cycle_release_on_presence_timeout(self) -> None:
        policy = AccountPolicyConfig(max_presence_minutes=30, cooldown_after_exit_minutes=10)
        pool = self._pool_with_account(
            active_room_id="room_1",
            session_entered_at=time.time() - 31 * 60,
            max_presence_minutes=30,
        )
        releases = run_pre_cycle_session_releases(pool, policy)
        self.assertEqual(len(releases), 1)
        snap = pool.get_runtime_snapshot("acc_1")
        assert snap is not None
        self.assertIsNone(snap.active_room_id)
        self.assertEqual(snap.health, AccountHealth.COOLING)

    def test_record_message_triggers_session_cap_release(self) -> None:
        policy = AccountPolicyConfig(max_messages_per_session=2, cooldown_after_exit_minutes=10)
        pool = self._pool_with_account(
            active_room_id="room_1",
            session_entered_at=time.time(),
            session_message_cap=2,
            messages_this_session=1,
        )
        release = record_successful_message(pool, "acc_1", policy)
        self.assertIsNotNone(release)
        snap = pool.get_runtime_snapshot("acc_1")
        assert snap is not None
        self.assertIsNone(snap.active_room_id)

    def test_min_message_gap_precondition(self) -> None:
        cfg = BehaviorAConfig(min_interval_between_messages_sec=90.0)
        snap = AccountRuntimeSnapshot(
            account_id="acc_1",
            last_own_message_monotonic=time.monotonic(),
        )
        ctx = BehaviorAContext(
            room=LiveRoomRuntimeSnapshot(room_id="r1", demand_score=80.0),
            account=snap,
        )
        result = preconditions_proactive_a(ctx, cfg)
        self.assertFalse(result.ok)
        self.assertEqual(result.reason, "min_message_gap")

    def test_check_session_release_reason_messages(self) -> None:
        policy = AccountPolicyConfig(max_messages_per_session=5)
        snap = AccountRuntimeSnapshot(
            account_id="acc_1",
            active_room_id="room_1",
            messages_this_session=5,
            session_message_cap=5,
        )
        reason = check_session_release_reason(snap, policy)
        self.assertIn("单场发言数", reason or "")


    def test_assign_rotation_alternates_first_pick(self) -> None:
        pool = AccountPool()
        pool.upsert(AccountRuntimeSnapshot(account_id="acc_1"))
        pool.upsert(AccountRuntimeSnapshot(account_id="acc_2"))
        first_ids = [e.snapshot.account_id for e in pool.available_for_assign_rotated()]
        second_ids = [e.snapshot.account_id for e in pool.available_for_assign_rotated()]
        self.assertEqual(first_ids, ["acc_1", "acc_2"])
        self.assertEqual(second_ids, ["acc_2", "acc_1"])


if __name__ == "__main__":
    unittest.main()
