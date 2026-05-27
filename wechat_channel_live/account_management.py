# -*- coding: utf-8 -*-
"""账号管理视图：将运行时快照聚合为运营侧可读字段。"""

from __future__ import annotations

import time
from dataclasses import asdict, dataclass
from datetime import datetime
from typing import Dict, Iterable, List, Mapping, Optional

from wechat_channel_live.account_pool import AccountPool, AccountPoolEntry
from wechat_channel_live.models import AccountHealth, AccountRuntimeSnapshot
from wechat_channel_live.scheduling_config import SchedulingConfig


@dataclass
class AccountManagementView:
    """账号管理列表单行（字段与运营规格对齐）。"""

    display_nickname: str
    account_id: str
    enabled: str
    operational_status: str
    current_live_room: str
    messages_today: int
    total_messages_lifetime: int
    last_message_at: str
    imported_at: str
    remark: str

    def to_dict(self) -> dict:
        return asdict(self)


def format_display_datetime(iso_str: str) -> str:
    """ISO 8601 → ``2026/4/23 14:32``；空值返回 ``—``。"""
    if not iso_str:
        return "—"
    try:
        dt = datetime.fromisoformat(iso_str)
        return dt.strftime("%Y/%m/%d %H:%M")
    except ValueError:
        return iso_str


def resolve_enabled_label(snap: AccountRuntimeSnapshot) -> str:
    return "启用" if snap.enabled else "停用"


def resolve_operational_status(
    snap: AccountRuntimeSnapshot,
    *,
    now: Optional[float] = None,
) -> str:
    """聚合 executor_status / health / 冷却期 → 可用 | 在场中 | 冷却中 | 异常。"""
    now = now or time.time()
    if snap.health == AccountHealth.ABNORMAL:
        return "异常"
    if snap.health == AccountHealth.COOLING:
        return "冷却中"
    if snap.executor_cooldown_until is not None and now < snap.executor_cooldown_until:
        return "冷却中"
    if snap.executor_status == "冷却中":
        return "冷却中"
    if snap.active_room_id:
        return "在场中"
    return "可用"


def resolve_room_display_name(
    room_id: Optional[str],
    room_names: Mapping[str, str],
) -> str:
    if not room_id:
        return "—"
    return room_names.get(room_id) or room_id


def build_room_name_map(
    cfg: SchedulingConfig,
    extra: Optional[Mapping[str, str]] = None,
) -> Dict[str, str]:
    names = {r.id: r.name for r in cfg.rooms}
    if extra:
        names.update(extra)
    return names


def build_account_management_view(
    entry: AccountPoolEntry,
    *,
    room_names: Mapping[str, str],
    now: Optional[float] = None,
) -> AccountManagementView:
    snap = entry.snapshot
    nickname = snap.display_nickname or snap.account_id
    return AccountManagementView(
        display_nickname=nickname,
        account_id=snap.account_id,
        enabled=resolve_enabled_label(snap),
        operational_status=resolve_operational_status(snap, now=now),
        current_live_room=resolve_room_display_name(snap.active_room_id, room_names),
        messages_today=snap.messages_today,
        total_messages_lifetime=entry.total_messages_lifetime,
        last_message_at=format_display_datetime(snap.last_message_at),
        imported_at=format_display_datetime(snap.imported_at),
        remark=snap.remark or "",
    )


def build_account_management_views(
    pool: AccountPool,
    cfg: SchedulingConfig,
    *,
    room_names: Optional[Mapping[str, str]] = None,
    now: Optional[float] = None,
) -> List[AccountManagementView]:
    names = build_room_name_map(cfg, room_names)
    now = now or time.time()
    pool.refresh_expired_cooldowns(now=now)
    return [
        build_account_management_view(entry, room_names=names, now=now)
        for entry in pool.iter_entries()
    ]


def account_management_views_as_dicts(views: Iterable[AccountManagementView]) -> List[dict]:
    return [v.to_dict() for v in views]
