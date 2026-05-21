# -*- coding: utf-8 -*-
"""账号池筛选（Step2）：可供调度决策引擎与执行层调用。"""

from __future__ import annotations

import time
from dataclasses import dataclass, field, replace
from typing import Iterable, List, Optional

from wechat_channel_live.models import AccountHealth, AccountRuntimeSnapshot


@dataclass
class AccountPoolEntry:
    snapshot: AccountRuntimeSnapshot
    total_messages_lifetime: int = 0
    has_abnormal_history: bool = False


@dataclass
class AccountPool:
    entries: List[AccountPoolEntry] = field(default_factory=list)

    def refresh_expired_cooldowns(self, now: Optional[float] = None) -> None:
        """冷却结束的账号恢复为可调度（健康状态 NORMAL，清除执行器冷却时间戳）。"""
        now = now or time.time()
        for i, e in enumerate(self.entries):
            s = e.snapshot
            if s.executor_cooldown_until is None or now < s.executor_cooldown_until:
                continue
            new_health = AccountHealth.NORMAL if s.health == AccountHealth.COOLING else s.health
            new_s = replace(
                s,
                executor_cooldown_until=None,
                executor_status=None,
                health=new_health,
            )
            self.entries[i] = AccountPoolEntry(
                snapshot=new_s,
                total_messages_lifetime=e.total_messages_lifetime,
                has_abnormal_history=e.has_abnormal_history,
            )

    def count_active_accounts_per_room(self) -> dict[str, int]:
        """统计各直播间当前活跃账号数（Step3：current_active_accounts）。"""
        counts: dict[str, int] = {}
        for e in self.entries:
            rid = e.snapshot.active_room_id
            if rid:
                counts[rid] = counts.get(rid, 0) + 1
        return counts

    def mark_assigned(self, account_id: str, room_id: str) -> None:
        """Step3 分配完成后标记账号进入直播间（避免下轮重复分配）。"""
        self.update_account_status(account_id, status="在场中", current_room=room_id)

    def available_for_assign(self) -> List[AccountPoolEntry]:
        """Step2：正常、未达日上限、当前未在播、且不在冷却期内的账号。"""
        self.refresh_expired_cooldowns()
        now = time.time()
        out: List[AccountPoolEntry] = []
        for e in self.entries:
            s = e.snapshot
            if not s.enabled:
                continue
            if s.health != AccountHealth.NORMAL:
                continue
            if s.executor_cooldown_until is not None and now < s.executor_cooldown_until:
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

    def get_runtime_snapshot(self, account_id: str) -> Optional[AccountRuntimeSnapshot]:
        for e in self.entries:
            if e.snapshot.account_id == account_id:
                return e.snapshot
        return None

    def reset_messages_this_session(self, account_id: str) -> None:
        """进入新一场直播间前，将单场发言计数清零（与执行层 ``post_count`` 对齐）。"""
        for i, e in enumerate(self.entries):
            if e.snapshot.account_id != account_id:
                continue
            s = e.snapshot
            self.entries[i] = AccountPoolEntry(
                snapshot=replace(s, messages_this_session=0),
                total_messages_lifetime=e.total_messages_lifetime,
                has_abnormal_history=e.has_abnormal_history,
            )
            return

    def record_message_sent(self, account_id: str) -> None:
        """成功发出一条内容后更新日计数与时间戳（用于单场上限与日上限、最小发言间隔）。"""
        for i, e in enumerate(self.entries):
            if e.snapshot.account_id != account_id:
                continue
            s = e.snapshot
            new_s = replace(
                s,
                messages_today=s.messages_today + 1,
                messages_this_session=s.messages_this_session + 1,
                last_own_message_monotonic=time.monotonic(),
            )
            self.entries[i] = AccountPoolEntry(
                snapshot=new_s,
                total_messages_lifetime=e.total_messages_lifetime,
                has_abnormal_history=e.has_abnormal_history,
            )
            return

    def update_account_status(
        self,
        account_id: str,
        *,
        status: str,
        current_room: Optional[str] = None,
        cooldown_until: Optional[float] = None,
    ) -> None:
        """供 ``SchedulerExecutor`` 使用：按账号 id 更新快照中的执行器状态与健康状态。"""
        for i, e in enumerate(self.entries):
            if e.snapshot.account_id != account_id:
                continue
            s = e.snapshot
            new_health = s.health
            if status == "冷却中":
                new_health = AccountHealth.COOLING
            elif status == "在场中":
                new_health = AccountHealth.NORMAL
            new_snap = replace(
                s,
                executor_status=status,
                active_room_id=current_room,
                executor_cooldown_until=cooldown_until,
                health=new_health,
            )
            self.entries[i] = AccountPoolEntry(
                snapshot=new_snap,
                total_messages_lifetime=e.total_messages_lifetime,
                has_abnormal_history=e.has_abnormal_history,
            )
            return
