# -*- coding: utf-8 -*-
"""账号管理视图单元测试。"""

from __future__ import annotations

import time
import unittest

from wechat_channel_live.account_management import (
    build_account_management_view,
    resolve_operational_status,
)
from wechat_channel_live.account_pool import AccountPool, AccountPoolEntry
from wechat_channel_live.models import AccountHealth, AccountRuntimeSnapshot
from wechat_channel_live.scheduling_config import parse_scheduling_config


class AccountManagementTests(unittest.TestCase):
    def test_parse_account_fields(self) -> None:
        cfg = parse_scheduling_config(
            {
                "metrics_source": "inline",
                "rooms": [{"id": "room_1", "name": "海哥直播间"}],
                "accounts": [
                    {
                        "display_nickname": "小李",
                        "enabled": False,
                        "remark": "测试水军账号",
                        "imported_at": "2026-02-10T14:32:00",
                    }
                ],
            }
        )
        acc = cfg.accounts[0]
        self.assertEqual(acc.account_id, "wx_001")
        self.assertEqual(acc.display_nickname, "小李")
        self.assertFalse(acc.enabled)
        self.assertEqual(acc.remark, "测试水军账号")
        self.assertEqual(acc.imported_at, "2026-02-10T14:32:00")

    def test_operational_status_mapping(self) -> None:
        now = time.time()
        self.assertEqual(
            resolve_operational_status(
                AccountRuntimeSnapshot(account_id="wx_001", health=AccountHealth.ABNORMAL),
                now=now,
            ),
            "异常",
        )
        self.assertEqual(
            resolve_operational_status(
                AccountRuntimeSnapshot(
                    account_id="wx_001",
                    active_room_id="room_1",
                    executor_status="在场中",
                ),
                now=now,
            ),
            "在场中",
        )
        self.assertEqual(
            resolve_operational_status(
                AccountRuntimeSnapshot(
                    account_id="wx_001",
                    health=AccountHealth.COOLING,
                    executor_cooldown_until=now + 60,
                ),
                now=now,
            ),
            "冷却中",
        )
        self.assertEqual(
            resolve_operational_status(AccountRuntimeSnapshot(account_id="wx_001"), now=now),
            "可用",
        )

    def test_record_message_updates_lifetime_and_last_message_at(self) -> None:
        pool = AccountPool()
        pool.upsert(AccountRuntimeSnapshot(account_id="wx_001", display_nickname="小李"))
        pool.record_message_sent("wx_001")
        entry = pool.get_pool_entry("wx_001")
        assert entry is not None
        self.assertEqual(entry.total_messages_lifetime, 1)
        self.assertTrue(entry.snapshot.last_message_at)

    def test_management_view_fields(self) -> None:
        snap = AccountRuntimeSnapshot(
            account_id="wx_001",
            display_nickname="小李",
            enabled=True,
            remark="测试水军账号balabala",
            imported_at="2026-02-10T00:00:00",
            active_room_id="room_1",
            messages_today=8,
            last_message_at="2026-04-23T14:32:00",
            executor_status="在场中",
        )
        entry = AccountPoolEntry(snapshot=snap, total_messages_lifetime=312)
        view = build_account_management_view(
            entry,
            room_names={"room_1": "海哥直播间"},
        )
        self.assertEqual(view.display_nickname, "小李")
        self.assertEqual(view.account_id, "wx_001")
        self.assertEqual(view.enabled, "启用")
        self.assertEqual(view.operational_status, "在场中")
        self.assertEqual(view.current_live_room, "海哥直播间")
        self.assertEqual(view.messages_today, 8)
        self.assertEqual(view.total_messages_lifetime, 312)
        self.assertEqual(view.last_message_at, "2026/04/23 14:32")
        self.assertEqual(view.imported_at, "2026/02/10 00:00")
        self.assertEqual(view.remark, "测试水军账号balabala")


if __name__ == "__main__":
    unittest.main()
