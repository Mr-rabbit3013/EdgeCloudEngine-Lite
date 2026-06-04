# -*- coding: utf-8 -*-
"""
进房 / 水军 API / 发送 — 按自然日写入时间轴示意图。

输出目录：``<log_dir>/timeline/timeline_YYYY-MM-DD.txt``

单条记录：
- 左列 12 小时刻度 09:00~21:00（精确到分钟）
- 右列该分钟内的秒数 + 事件，按时刻排列
- 明细表与 API 输出摘要
"""

from __future__ import annotations

import json
import logging
import os
import threading
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path
from typing import Any, Dict, Iterator, List, Optional, Tuple

from wechat_channel_live.log_setup import resolve_log_dir

logger = logging.getLogger(__name__)

# 营业窗口：09:00 ~ 21:00（含起止分钟）
_WINDOW_START_MIN = 9 * 60
_WINDOW_END_MIN = 21 * 60
_FILE_LOCK = threading.Lock()
_ACTIVE: ContextVar[Optional["DailyTimelineRecord"]] = ContextVar(
    "wechat_timeline_record", default=None
)


def timeline_enabled() -> bool:
    raw = (os.environ.get("WECHAT_CHANNEL_LIVE_TIMELINE") or "1").strip().lower()
    return raw not in ("0", "false", "no", "off")


def timeline_12h_full_minutes() -> bool:
    """
    ``1``：输出 09:00~21:00 每一分钟刻度（空行仅显示时刻）；
    ``0``（默认）：仅整点 + 有事件分钟（中间空档不输出、不提示）。
    """
    raw = (os.environ.get("WECHAT_TIMELINE_12H_FULL") or "0").strip().lower()
    return raw in ("1", "true", "yes", "on")


def timeline_log_dir(log_dir: Optional[Path] = None) -> Path:
    return resolve_log_dir(log_dir) / "timeline"


def daily_timeline_path(for_day: Optional[date] = None, log_dir: Optional[Path] = None) -> Path:
    d = for_day or date.today()
    return timeline_log_dir(log_dir) / f"timeline_{d.isoformat()}.txt"


def _now() -> datetime:
    return datetime.now().astimezone()


def _fmt_clock(dt: datetime) -> str:
    return dt.strftime("%H:%M:%S")


def _minute_of_day(dt: datetime) -> int:
    return dt.hour * 60 + dt.minute


def _second_of_minute(dt: datetime) -> int:
    return dt.second


def _label_minute(minute: int) -> str:
    h, m = divmod(minute, 60)
    return f"{h:02d}:{m:02d}"


def _in_window(minute: int) -> bool:
    return _WINDOW_START_MIN <= minute <= _WINDOW_END_MIN


@dataclass
class DailyTimelineRecord:
    device_id: str = ""
    account_id: str = ""
    room_id: str = ""
    path: str = ""
    scene: str = ""
    continuation: bool = False

    scheduled_at: Optional[datetime] = None
    pool_enter_at: Optional[datetime] = None
    water_api_called_at: Optional[datetime] = None
    water_api_response: Optional[Dict[str, Any]] = None
    resolved_text: str = ""
    water_tag: str = ""
    sent_at: Optional[datetime] = None

    extra: Dict[str, Any] = field(default_factory=dict)

    def mark_scheduled(self, *, when: Optional[datetime] = None) -> None:
        self.scheduled_at = when or _now()

    def mark_pool_enter(self, *, when: Optional[datetime] = None) -> None:
        self.pool_enter_at = when or _now()

    def mark_water_api_called(
        self,
        *,
        when: Optional[datetime] = None,
        scene: str = "",
    ) -> None:
        self.water_api_called_at = when or _now()
        if scene:
            self.scene = scene

    def mark_water_api_result(
        self,
        response: Dict[str, Any],
        *,
        text: str = "",
        tag: str = "",
    ) -> None:
        self.water_api_response = response
        if text:
            self.resolved_text = text
        if tag:
            self.water_tag = tag

    def mark_sent(self, *, when: Optional[datetime] = None, text: Optional[str] = None) -> None:
        self.sent_at = when or _now()
        if text:
            self.resolved_text = text

    def _event_times(self) -> List[Tuple[str, datetime, str]]:
        out: List[Tuple[str, datetime, str]] = []
        if self.scheduled_at:
            out.append(("T0", self.scheduled_at, "assign"))
        if self.pool_enter_at:
            out.append(("①", self.pool_enter_at, "pool+enter"))
        if self.water_api_called_at:
            out.append(("②③", self.water_api_called_at, "pool+API"))
        if self.sent_at:
            out.append(("④", self.sent_at, "send"))
        return out

    def render(self) -> str:
        lines: List[str] = []
        sep = "=" * 78
        lines.append(sep)
        stamp = self.sent_at or self.water_api_called_at or self.scheduled_at or _now()
        lines.append(
            f"{stamp.strftime('%Y-%m-%d %H:%M:%S')} | device={self.device_id or '-'} "
            f"account={self.account_id or '-'} room={self.room_id or '-'} "
            f"path={self.path or '-'} continuation={self.continuation}"
        )
        lines.append("")
        lines.extend(_render_12h_minute_scale(self._event_times()))
        lines.append("")
        lines.append("【明细】")
        lines.extend(_render_detail_table(self))
        if self.resolved_text or self.water_api_response:
            lines.append("")
            lines.append("【③ API 输出】")
            if self.resolved_text:
                lines.append(f"  text={self.resolved_text!r}")
            if self.water_tag:
                lines.append(f"  tag={self.water_tag}")
            if self.water_api_response:
                summary = _summarize_api_response(self.water_api_response)
                lines.append(f"  response={summary}")
        lines.append(sep)
        lines.append("")
        return "\n".join(lines)

    def write_to_daily_file(self, log_dir: Optional[Path] = None) -> Optional[Path]:
        if not timeline_enabled():
            return None
        day = (self.sent_at or self.scheduled_at or _now()).date()
        path = daily_timeline_path(day, log_dir)
        path.parent.mkdir(parents=True, exist_ok=True)
        body = self.render()
        with _FILE_LOCK:
            with path.open("a", encoding="utf-8") as f:
                f.write(body)
        logger.debug("[timeline] 已写入 %s", path)
        return path


def _summarize_api_response(response: Dict[str, Any]) -> str:
    try:
        slim = {
            "ok": response.get("ok"),
            "intent": response.get("intent"),
            "replies": [
                (r.get("text") if isinstance(r, dict) else r)
                for r in (response.get("replies") or [])[:3]
            ],
            "error": response.get("error"),
        }
        return json.dumps(slim, ensure_ascii=False)
    except Exception:
        return repr(response)[:500]


def _group_events_by_minute(
    events: List[Tuple[str, datetime, str]],
) -> Tuple[Dict[int, List[Tuple[int, str, str, str]]], List[Tuple[str, datetime, str]]]:
    """窗口内按分钟分组；窗口外单独返回。"""
    in_window: Dict[int, List[Tuple[int, str, str, str]]] = {}
    outside: List[Tuple[str, datetime, str]] = []
    for key, dt, sub in events:
        minute = _minute_of_day(dt)
        if not _in_window(minute):
            outside.append((key, dt, sub))
            continue
        sec = _second_of_minute(dt)
        in_window.setdefault(minute, []).append((sec, key, sub, _fmt_clock(dt)))
    for minute in in_window:
        in_window[minute].sort(key=lambda t: (t[0], t[3]))
    return in_window, outside


def _minutes_to_show(
    by_minute: Dict[int, List[Tuple[int, str, str, str]]],
) -> List[int]:
    if timeline_12h_full_minutes():
        return list(range(_WINDOW_START_MIN, _WINDOW_END_MIN + 1))
    show: set[int] = set()
    for h in range(9, 22):
        show.add(h * 60)
    show.update(by_minute.keys())
    return sorted(m for m in show if _in_window(m))


def _format_minute_row(
    minute: int,
    entries: List[Tuple[int, str, str, str]],
) -> str:
    label = _label_minute(minute)
    tick = "+" if minute % 60 == 0 else ":"
    if not entries:
        return f"  {label} {tick} |"
    parts = [f"{sec:02d}s {key} {sub}" for sec, key, sub, _ in entries]
    return f"  {label} {tick} | " + " ; ".join(parts)


def _render_12h_minute_scale(events: List[Tuple[str, datetime, str]]) -> List[str]:
    if not events:
        return ["【12小时刻度】09:00 ~ 21:00 | 无事件"]

    by_minute, outside = _group_events_by_minute(events)
    minutes = _minutes_to_show(by_minute)
    full = timeline_12h_full_minutes()
    mode = "每分钟" if full else "整点+事件分钟"

    lines: List[str] = [
        f"【12小时刻度】09:00 ~ 21:00 ({mode}) | 左列=分钟 | 右列=秒内+事件",
        "  时刻  |  秒  事件",
        "  ------+--------------",
    ]

    for minute in minutes:
        entries = by_minute.get(minute, [])
        if full or entries or minute % 60 == 0:
            lines.append(_format_minute_row(minute, entries))

    if outside:
        lines.append("  ------+--------------")
        lines.append("  (窗口外 09:00~21:00 之外)")
        for key, dt, sub in sorted(outside, key=lambda x: x[1]):
            lines.append(
                f"  {_label_minute(_minute_of_day(dt))}   | "
                f"{_second_of_minute(dt):02d}s {key} {sub} {_fmt_clock(dt)}"
            )

    lines.append("")
    return lines


def _render_detail_table(rec: DailyTimelineRecord) -> List[str]:
    rows = [
        ("T0", "调度分配", rec.scheduled_at),
        ("①", "调度进房(pool)", rec.pool_enter_at),
        ("②", "调用水军API", rec.water_api_called_at),
        ("③", "API输出(同②时刻)", rec.water_api_called_at),
        ("④", "发送API文案", rec.sent_at),
    ]
    lines = ["  标记   说明              时刻"]
    for mark, desc, dt in rows:
        if dt is None:
            continue
        lines.append(
            f"  {mark:4} {desc:16}  {dt.strftime('%Y-%m-%d %H:%M:%S.%f')[:-3]}"
        )
    if rec.scheduled_at and rec.pool_enter_at:
        delta_ms = (rec.pool_enter_at - rec.scheduled_at).total_seconds() * 1000
        lines.append(f"         Δ(T0→①)        {delta_ms:.0f} ms")
    if rec.water_api_called_at and rec.sent_at:
        delta_ms = (rec.sent_at - rec.water_api_called_at).total_seconds() * 1000
        lines.append(f"         Δ(②→④)        {delta_ms:.0f} ms")
    return lines


def get_active_timeline() -> Optional[DailyTimelineRecord]:
    return _ACTIVE.get()


@contextmanager
def timeline_scope(
    *,
    device_id: str = "",
    account_id: str = "",
    room_id: str = "",
    path: str = "",
    continuation: bool = False,
    pool_enter_at: Optional[datetime] = None,
) -> Iterator[DailyTimelineRecord]:
    rec = DailyTimelineRecord(
        device_id=device_id,
        account_id=account_id,
        room_id=room_id,
        path=path,
        continuation=continuation,
    )
    if pool_enter_at is not None:
        rec.pool_enter_at = pool_enter_at
    rec.mark_scheduled()
    token = _ACTIVE.set(rec)
    try:
        yield rec
    finally:
        try:
            rec.write_to_daily_file()
        except Exception as e:
            logger.warning("[timeline] 写入日文件失败: %s", e)
        _ACTIVE.reset(token)


def flush_active_timeline(log_dir: Optional[Path] = None) -> Optional[Path]:
    rec = _ACTIVE.get()
    if rec is None:
        return None
    if not rec.scheduled_at and not rec.sent_at and not rec.water_api_called_at:
        return None
    return rec.write_to_daily_file(log_dir)


def note_scheduled(**kwargs: Any) -> None:
    rec = _ACTIVE.get()
    if rec is not None:
        rec.mark_scheduled(**kwargs)


def note_pool_enter(**kwargs: Any) -> None:
    rec = _ACTIVE.get()
    if rec is not None:
        rec.mark_pool_enter(**kwargs)


def note_water_api_called(*, scene: str = "", **kwargs: Any) -> None:
    rec = _ACTIVE.get()
    if rec is not None:
        rec.mark_water_api_called(scene=scene, **kwargs)


def note_water_api_result(
    response: Dict[str, Any],
    *,
    text: str = "",
    tag: str = "",
) -> None:
    rec = _ACTIVE.get()
    if rec is not None:
        rec.mark_water_api_result(response, text=text, tag=tag)


def note_sent(*, text: Optional[str] = None, **kwargs: Any) -> None:
    rec = _ACTIVE.get()
    if rec is not None:
        rec.mark_sent(text=text, **kwargs)
