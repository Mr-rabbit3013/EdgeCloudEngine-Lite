# -*- coding: utf-8 -*-
"""账号池筛选（Step2）：可供调度决策引擎与执行层调用。"""

from __future__ import annotations

import time
from dataclasses import dataclass, field, replace
from datetime import datetime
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
    _assign_rotation: int = field(default=0, repr=False)

    def available_for_assign_rotated(self) -> List[AccountPoolEntry]:
        """
        Step3 用：在 ``available_for_assign`` 基础上轮转起始账号，避免每轮总分配到 acc_1。

        单直播间且 M=1 时，连续多轮会在各可用账号间轮流分配。
        """
        items = self.available_for_assign()
        if len(items) <= 1:
            return items
        offset = self._assign_rotation % len(items)
        self._assign_rotation += 1
        return items[offset:] + items[:offset]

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
        self.mark_enter_room(account_id, room_id)

    def mark_enter_room(
        self,
        account_id: str,
        room_id: str,
        *,
        demand_score_at_entry: float = 0.0,
        presence_target_sec: Optional[float] = None,
    ) -> None:
        """账号进入直播间：清零单场发言计数并记录进场时间。"""
        now = time.time()
        self.reset_messages_this_session(account_id)
        for i, e in enumerate(self.entries):
            if e.snapshot.account_id != account_id:
                continue
            s = e.snapshot
            new_s = replace(
                s,
                executor_status="在场中",
                active_room_id=room_id,
                session_entered_at=now,
                session_demand_score_at_entry=demand_score_at_entry,
                session_presence_target_sec=presence_target_sec,
                pending_exit_at=None,
                pending_exit_reason=None,
                health=AccountHealth.NORMAL,
                executor_cooldown_until=None,
            )
            self.entries[i] = AccountPoolEntry(
                snapshot=new_s,
                total_messages_lifetime=e.total_messages_lifetime,
                has_abnormal_history=e.has_abnormal_history,
            )
            return

    def schedule_pending_exit(
        self,
        account_id: str,
        *,
        execute_at: float,
        reason: str,
    ) -> bool:
        """登记计划退场（仍保留 active_room_id，到达时刻后再 release）。"""
        for i, e in enumerate(self.entries):
            if e.snapshot.account_id != account_id:
                continue
            s = e.snapshot
            if not s.active_room_id:
                return False
            if s.pending_exit_at is not None:
                return False
            new_s = replace(
                s,
                pending_exit_at=execute_at,
                pending_exit_reason=reason,
                executor_status="计划退场",
            )
            self.entries[i] = AccountPoolEntry(
                snapshot=new_s,
                total_messages_lifetime=e.total_messages_lifetime,
                has_abnormal_history=e.has_abnormal_history,
            )
            return True
        return False

    def process_due_pending_exits(self, now: Optional[float] = None) -> List[str]:
        """返回计划退场时刻已到、等待 RPA 真机执行的账号 ID（不修改状态）。"""
        now = now or time.time()
        due: List[str] = []
        for e in self.entries:
            s = e.snapshot
            if s.pending_exit_at is not None and now >= s.pending_exit_at:
                due.append(s.account_id)
        return due

    def release_with_cooldown(
        self,
        account_id: str,
        cooldown_minutes: int,
        *,
        reason: str = "",
    ) -> None:
        """退出直播间并进入冷却期。"""
        now = time.time()
        cooldown_until = now + max(0, cooldown_minutes) * 60.0
        for i, e in enumerate(self.entries):
            if e.snapshot.account_id != account_id:
                continue
            s = e.snapshot
            new_s = replace(
                s,
                executor_status="冷却中",
                active_room_id=None,
                session_entered_at=None,
                session_demand_score_at_entry=0.0,
                session_presence_target_sec=None,
                pending_exit_at=None,
                pending_exit_reason=None,
                last_exit_at=now,
                executor_cooldown_until=cooldown_until,
                health=AccountHealth.COOLING,
            )
            self.entries[i] = AccountPoolEntry(
                snapshot=new_s,
                total_messages_lifetime=e.total_messages_lifetime,
                has_abnormal_history=e.has_abnormal_history,
            )
            return

    def _passes_base_assign_checks(self, s: AccountRuntimeSnapshot, now: float) -> bool:
        if not s.enabled:
            return False
        if s.health != AccountHealth.NORMAL:
            return False
        if s.executor_cooldown_until is not None and now < s.executor_cooldown_until:
            return False
        if s.messages_today >= s.daily_message_cap:
            return False
        return True

    def _passes_message_gap(self, s: AccountRuntimeSnapshot, min_gap_sec: float) -> bool:
        if min_gap_sec <= 0 or s.last_own_message_monotonic <= 0:
            return True
        return (time.monotonic() - s.last_own_message_monotonic) >= min_gap_sec

    def available_for_assign(self) -> List[AccountPoolEntry]:
        """Step2：正常、未达日上限、当前未在播、且不在冷却期内的账号。"""
        self.refresh_expired_cooldowns()
        now = time.time()
        out: List[AccountPoolEntry] = []
        for e in self.entries:
            s = e.snapshot
            if not self._passes_base_assign_checks(s, now):
                continue
            if s.active_room_id is not None:
                continue
            out.append(e)
        return out

    def continuation_assignable_for_rooms(
        self,
        room_ids: List[str],
        *,
        min_gap_between_messages_sec: float = 0.0,
    ) -> dict[str, List[AccountPoolEntry]]:
        """
        已在目标直播间、本轮可继续发言的账号（按 room_id 分组）。

        用于同房间续发弹幕：调度仍分配该账号，RPA 跳过进房仅发评。
        """
        self.refresh_expired_cooldowns()
        now = time.time()
        want = {rid for rid in room_ids if rid}
        by_room: dict[str, List[AccountPoolEntry]] = {}
        for e in self.entries:
            s = e.snapshot
            rid = s.active_room_id
            if not rid or rid not in want:
                continue
            if s.pending_exit_at is not None:
                continue
            if not self._passes_base_assign_checks(s, now):
                continue
            session_cap = s.session_message_cap
            if s.messages_this_session >= session_cap:
                continue
            if not self._passes_message_gap(s, min_gap_between_messages_sec):
                continue
            by_room.setdefault(rid, []).append(e)
        return by_room

    def has_continuation_or_new_assignable(
        self,
        room_ids: List[str],
        *,
        min_gap_between_messages_sec: float = 0.0,
    ) -> bool:
        if self.available_for_assign():
            return True
        cont = self.continuation_assignable_for_rooms(
            room_ids,
            min_gap_between_messages_sec=min_gap_between_messages_sec,
        )
        return any(cont.values())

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

    def iter_entries(self) -> Iterable[AccountPoolEntry]:
        for e in self.entries:
            yield e

    def get_pool_entry(self, account_id: str) -> Optional[AccountPoolEntry]:
        for e in self.entries:
            if e.snapshot.account_id == account_id:
                return e
        return None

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
        now_iso = datetime.now().astimezone().replace(microsecond=0).isoformat(timespec="seconds")
        for i, e in enumerate(self.entries):
            if e.snapshot.account_id != account_id:
                continue
            s = e.snapshot
            new_s = replace(
                s,
                messages_today=s.messages_today + 1,
                messages_this_session=s.messages_this_session + 1,
                last_own_message_monotonic=time.monotonic(),
                last_message_at=now_iso,
            )
            self.entries[i] = AccountPoolEntry(
                snapshot=new_s,
                total_messages_lifetime=e.total_messages_lifetime + 1,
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
        """供账号池状态更新使用：按账号 id 更新快照中的执行器状态与健康状态。"""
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
