# -*- coding: utf-8 -*-
"""账号池筛选（Step2 最小实现）：可供调度层调用。"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Iterable, List

from wechat_channel_live.models import AccountHealth, AccountRuntimeSnapshot


@dataclass
class AccountPoolEntry:
    snapshot: AccountRuntimeSnapshot
    total_messages_lifetime: int = 0
    has_abnormal_history: bool = False


@dataclass
class AccountPool:
    entries: List[AccountPoolEntry] = field(default_factory=list)

    def available_for_assign(self) -> List[AccountPoolEntry]:
        out: List[AccountPoolEntry] = []
        for e in self.entries:
            s = e.snapshot
            if not s.enabled or s.health != AccountHealth.NORMAL:
                continue
            if s.messages_today >= s.daily_message_cap:
                continue
            if s.active_room_id is not None:
                continue
            out.append(e)
        return out

    def upsert(self, snap: AccountRuntimeSnapshot) -> None:
        for i, e in enumerate(self.entries):
            if e.snapshot.account_id == snap.account_id:
                self.entries[i] = AccountPoolEntry(
                    snapshot=snap,
                    total_messages_lifetime=e.total_messages_lifetime,
                    has_abnormal_history=e.has_abnormal_history,
                )
                return
        self.entries.append(AccountPoolEntry(snapshot=snap))

    def iter_snapshots(self) -> Iterable[AccountRuntimeSnapshot]:
        for e in self.entries:
            yield e.snapshot
