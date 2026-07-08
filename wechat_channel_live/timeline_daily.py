# -*- coding: utf-8 -*-
"""
进房 / 水军 API / 发送 — 按自然日写入时间轴示意图。

输出目录：``<log_dir>/timeline/timeline_YYYY-MM-DD.txt``

单条记录（``timeline.layout`` / ``WECHAT_TIMELINE_LAYOUT`` 切换）：

- **vertical**：左列 07:00~次日02:30 分钟刻度，横轴 0~59 秒
- **horizontal**：24 条小时横线 + 事件纵轴行，横轴精确到秒
- **gantt**：半小时画布甘特图 HTML（进/退房红；弹幕 A橙 B黄 C绿；坐标见 ``timeline_gantt``）
- API 输出摘要（vertical/horizontal 写入 txt；gantt 文案写入发送明细表）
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

# vertical / gantt：营业窗口 07:00 ~ 次日 02:30（含起止分钟；跨午夜）
_WINDOW_START_MIN = 7 * 60
_WINDOW_OVERNIGHT_END_MIN = 2 * 60 + 30
# vertical：每分钟行内横轴 0~59 秒（1 格 ≈ 1 秒）
_MINUTE_CANVAS_WIDTH = 60
# horizontal：每小时横轴宽度（映射 0~3599 秒）
_HOUR_CANVAS_WIDTH = 48
# horizontal：事件行横轴宽度（映射 0~86399 秒）
_DAY_CANVAS_WIDTH = 72
_SECONDS_PER_DAY = 86400
_SECONDS_PER_HOUR = 3600

_FILE_LOCK = threading.Lock()
_ACTIVE: ContextVar[Optional["DailyTimelineRecord"]] = ContextVar(
    "wechat_timeline_record", default=None
)
_LAYOUT: ContextVar[str] = ContextVar("wechat_timeline_layout", default="vertical")


def timeline_enabled() -> bool:
    raw = (os.environ.get("WECHAT_CHANNEL_LIVE_TIMELINE") or "1").strip().lower()
    return raw not in ("0", "false", "no", "off")


def normalize_timeline_layout(raw: str) -> str:
    v = (raw or "vertical").strip().lower()
    if v in ("horizontal", "h", "24h"):
        return "horizontal"
    if v in ("gantt", "g", "feishu"):
        return "gantt"
    return "vertical"


def resolve_timeline_layout(explicit: Optional[str] = None) -> str:
    """优先级：显式参数 > 上下文 > 环境变量 > vertical。"""
    if explicit is not None and str(explicit).strip():
        return normalize_timeline_layout(str(explicit))
    try:
        ctx = _LAYOUT.get()
        if ctx:
            return normalize_timeline_layout(ctx)
    except LookupError:
        pass
    env = (os.environ.get("WECHAT_TIMELINE_LAYOUT") or "").strip()
    if env:
        return normalize_timeline_layout(env)
    return "vertical"


def timeline_12h_full_minutes() -> bool:
    """
    ``1``：输出 07:00~次日02:30 每一分钟刻度（空行仅显示时刻）；
    ``0``（默认）：仅整点 + 有事件分钟（中间空档不输出、不提示）。
    """
    raw = (os.environ.get("WECHAT_TIMELINE_12H_FULL") or "0").strip().lower()
    return raw in ("1", "true", "yes", "on")


def timeline_log_dir(log_dir: Optional[Path] = None) -> Path:
    return resolve_log_dir(log_dir) / "timeline"


def daily_timeline_path(
    for_day: Optional[date] = None,
    log_dir: Optional[Path] = None,
    *,
    layout: Optional[str] = None,
) -> Path:
    """vertical/horizontal → ``.txt``；gantt → ``.html``。"""
    d = for_day or date.today()
    lay = normalize_timeline_layout(layout or resolve_timeline_layout())
    if lay == "gantt":
        return timeline_log_dir(log_dir) / f"timeline_{d.isoformat()}_gantt.html"
    return timeline_log_dir(log_dir) / f"timeline_{d.isoformat()}_{lay}.txt"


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


def timeline_window_label() -> str:
    return "07:00~次日02:30"


def timeline_window_total_minutes() -> int:
    """07:00~24:00 与 00:00~02:30 合计分钟数。"""
    return (24 * 60 - _WINDOW_START_MIN) + _WINDOW_OVERNIGHT_END_MIN


def timeline_gantt_slot_starts() -> List[int]:
    """甘特图小时画布起始分钟（07:00~23:00，再 00:00/01:00/02:00）。"""
    return [h * 60 for h in range(7, 24)] + [0, 60, 120]


def gantt_slot_duration_minutes(slot_start: int) -> int:
    if slot_start == 120:
        return 30
    return 60


def gantt_slot_start_minute(dt: datetime) -> Optional[int]:
    m = _minute_of_day(dt)
    if not _in_window(m):
        return None
    if m <= _WINDOW_OVERNIGHT_END_MIN:
        if m < 60:
            return 0
        if m < 120:
            return 60
        return 120
    if m < _WINDOW_START_MIN:
        return None
    return _WINDOW_START_MIN + ((m - _WINDOW_START_MIN) // 60) * 60


def _in_window(minute: int) -> bool:
    if minute <= _WINDOW_OVERNIGHT_END_MIN:
        return True
    if minute >= _WINDOW_START_MIN:
        return True
    return False


def _seconds_of_day(dt: datetime) -> int:
    return dt.hour * 3600 + dt.minute * 60 + dt.second


def _seconds_in_hour(dt: datetime) -> int:
    return dt.minute * 60 + dt.second


def _col_for_seconds_in_hour(sec: int, width: int) -> int:
    if width <= 1:
        return 0
    sec = max(0, min(_SECONDS_PER_HOUR - 1, sec))
    return int(sec / _SECONDS_PER_HOUR * (width - 1) + 0.5)


def _col_for_seconds_in_day(sec: int, width: int) -> int:
    if width <= 1:
        return 0
    sec = max(0, min(_SECONDS_PER_DAY - 1, sec))
    return int(sec / _SECONDS_PER_DAY * (width - 1) + 0.5)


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
    session_enter_at: Optional[datetime] = None
    water_api_called_at: Optional[datetime] = None
    water_api_response: Optional[Dict[str, Any]] = None
    resolved_text: str = ""
    water_tag: str = ""
    sent_at: Optional[datetime] = None
    sent_behavior_kind: str = ""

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

    def mark_sent(
        self,
        *,
        when: Optional[datetime] = None,
        text: Optional[str] = None,
        behavior_kind: str = "",
    ) -> None:
        self.sent_at = when or _now()
        if behavior_kind:
            self.sent_behavior_kind = behavior_kind
        if text:
            self.resolved_text = text

    def _event_times(self) -> List[Tuple[str, datetime, str]]:
        out: List[Tuple[str, datetime, str]] = []
        if self.scheduled_at:
            out.append(("T0", self.scheduled_at, "assign"))
        enter_at = self.pool_enter_at or self.session_enter_at
        if enter_at:
            out.append(("①", enter_at, "pool+enter"))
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
        layout = resolve_timeline_layout()
        events = self._event_times()
        meta = (
            f"device={self.device_id or '-'} account={self.account_id or '-'} "
            f"room={self.room_id or '-'} path={self.path or '-'}"
        )
        if layout == "horizontal":
            lines.extend(_render_horizontal_timeline(events))
        elif layout == "gantt":
            lines.append("(甘特图仅输出 HTML，见 timeline_YYYY-MM-DD_gantt.html)")
        else:
            lines.extend(_render_12h_minute_scale(events))
        if layout != "gantt" and (self.resolved_text or self.water_api_response):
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
        day = (self.sent_at or self.pool_enter_at or self.scheduled_at or _now()).date()
        lay = resolve_timeline_layout()
        if lay == "gantt":
            from wechat_channel_live.timeline_gantt import (
                append_events_and_refresh_html,
                record_to_gantt_events,
            )

            gantt_events = record_to_gantt_events(self)
            if not gantt_events:
                logger.debug("[timeline] 甘特图跳过：无进房/发送事件")
                return None

            timeline_dir = timeline_log_dir(log_dir)
            with _FILE_LOCK:
                path = append_events_and_refresh_html(
                    timeline_dir,
                    day.isoformat(),
                    gantt_events,
                )
            logger.debug("[timeline] 甘特图 HTML 已刷新 %s", path)
            return path

        path = daily_timeline_path(day, log_dir, layout=lay)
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
        minutes = list(range(_WINDOW_START_MIN, 24 * 60))
        minutes.extend(range(0, _WINDOW_OVERNIGHT_END_MIN + 1))
        return minutes
    show: set[int] = set()
    for h in range(7, 24):
        show.add(h * 60)
    for h in range(0, 3):
        show.add(h * 60)
    show.update(by_minute.keys())
    return sorted(m for m in show if _in_window(m))


def _col_in_minute(sec: int, width: int = _MINUTE_CANVAS_WIDTH) -> int:
    """分钟内秒数 0~59 映射到横轴列。"""
    sec = max(0, min(59, sec))
    if width <= 1:
        return 0
    if width >= 60:
        return sec
    return int(sec / 59 * (width - 1) + 0.5)


def _minute_second_axis_header(width: int = _MINUTE_CANVAS_WIDTH) -> str:
    ticks = (0, 15, 30, 45, 59)
    row = [" "] * width
    for s in ticks:
        c = _col_in_minute(s, width)
        if 0 <= c < width:
            row[c] = "|"
    labels = "  ".join(f"{s}s" for s in ticks)
    return f"        |{''.join(row)}|  ({labels})"


def _format_minute_row(
    minute: int,
    entries: List[Tuple[int, str, str, str]],
) -> str:
    label = _label_minute(minute)
    tick = "+" if minute % 60 == 0 else ":"
    canvas = ["."] * _MINUTE_CANVAS_WIDTH
    for sec, key, sub, _clock in entries:
        c = _col_in_minute(sec, _MINUTE_CANVAS_WIDTH)
        canvas[c] = "o" if canvas[c] == "." else "*"
    body = f"|{''.join(canvas)}|"
    if not entries:
        return f"  {label} {tick} {body}"
    parts = [f"{sec:02d}s {key} {sub}" for sec, key, sub, _ in entries]
    return f"  {label} {tick} {body} " + " ; ".join(parts)


def _render_12h_minute_scale(events: List[Tuple[str, datetime, str]]) -> List[str]:
    if not events:
        return [f"【营业刻度】{timeline_window_label()} | 无事件"]

    by_minute, outside = _group_events_by_minute(events)
    minutes = _minutes_to_show(by_minute)
    full = timeline_12h_full_minutes()
    mode = "每分钟" if full else "整点+事件分钟"

    lines: List[str] = [
        f"【营业刻度】{timeline_window_label()} ({mode}) | 左列=分钟 | 横轴=0~59秒",
        _minute_second_axis_header(_MINUTE_CANVAS_WIDTH),
        "  ------+-" + "-" * _MINUTE_CANVAS_WIDTH + "-+------------------",
    ]

    for minute in minutes:
        entries = by_minute.get(minute, [])
        if full or entries or minute % 60 == 0:
            lines.append(_format_minute_row(minute, entries))

    if outside:
        lines.append("  ------+-" + "-" * _MINUTE_CANVAS_WIDTH + "-+------------------")
        lines.append(f"  (窗口外 {timeline_window_label()} 之外)")
        for key, dt, sub in sorted(outside, key=lambda x: _seconds_of_day(x[1])):
            sec = _second_of_minute(dt)
            c = _col_in_minute(sec, _MINUTE_CANVAS_WIDTH)
            canvas = [" "] * _MINUTE_CANVAS_WIDTH
            canvas[c] = "o"
            lines.append(
                f"  {_label_minute(_minute_of_day(dt))}   "
                f"|{''.join(canvas)}| {sec:02d}s {key} {sub} {_fmt_clock(dt)}"
            )

    lines.append("")
    return lines


def _hour_axis_header(width: int) -> str:
    """单小时横轴刻度：0s / 15m / 30m / 45m / 60m。"""
    ticks = (0, 900, 1800, 2700, 3599)
    labels = ("0s", "15m", "30m", "45m", "60m")
    cols = [_col_for_seconds_in_hour(t, width) for t in ticks]
    line = [" "] * width
    for c in cols:
        if 0 <= c < width:
            line[c] = "|"
    label_parts = []
    for lab, c in zip(labels, cols):
        label_parts.append(f"{lab:>4}@{c}")
    return f"        |{''.join(line)}|  ({', '.join(label_parts)})"


def _day_axis_header(width: int) -> str:
    line = ["-"] * width
    hour_cols: List[int] = []
    for h in range(25):
        c = _col_for_seconds_in_day(h * 3600, width)
        hour_cols.append(c)
        if 0 <= c < width:
            line[c] = "|"
    labels = " ".join(f"{h:02d}" for h in range(0, 25, 3))
    return f"        |{''.join(line)}|  时: {labels}"


def _render_hour_lines(events: List[Tuple[str, datetime, str]]) -> List[str]:
    """24 条横线：每小时一行，横轴为该小时内 0~3599 秒。"""
    by_hour: Dict[int, List[Tuple[int, int, str, str, str]]] = {}
    for key, dt, sub in events:
        h = dt.hour
        sec = _seconds_in_hour(dt)
        col = _col_for_seconds_in_hour(sec, _HOUR_CANVAS_WIDTH)
        by_hour.setdefault(h, []).append((col, sec, key, sub, _fmt_clock(dt)))
    for h in by_hour:
        by_hour[h].sort(key=lambda x: (x[1], x[4]))

    lines: List[str] = [
        "  [24小时时刻线] 每小时一条横线，横轴=该小时内秒",
        _hour_axis_header(_HOUR_CANVAS_WIDTH),
        "  ------+-" + "-" * _HOUR_CANVAS_WIDTH + "-+------------------",
    ]
    for h in range(24):
        label = f"{h:02d}:00"
        markers = by_hour.get(h, [])
        row = ["."] * _HOUR_CANVAS_WIDTH
        for col, sec, key, sub, clock in markers:
            if 0 <= col < _HOUR_CANVAS_WIDTH:
                row[col] = "o" if row[col] == "." else "*"
        if markers:
            ev = " ; ".join(
                f"{sec:04d}s {k} {s} {c}" for _, sec, k, s, c in markers
            )
            lines.append(f"  {label} |{''.join(row)}| {ev}")
        else:
            lines.append(f"  {label} |{''.join(row)}|")
    return lines


def _render_event_rows(events: List[Tuple[str, datetime, str]]) -> List[str]:
    """纵轴=事件，横轴=当日 0~86399 秒。"""
    lines: List[str] = [
        "",
        "  [事件行] 纵轴=事件，横轴=当日总秒(精确到s)",
        _day_axis_header(_DAY_CANVAS_WIDTH),
        "  ------+-" + "-" * _DAY_CANVAS_WIDTH + "-+------------------",
    ]
    for key, dt, sub in sorted(events, key=lambda x: _seconds_of_day(x[1])):
        sec = _seconds_of_day(dt)
        col = _col_for_seconds_in_day(sec, _DAY_CANVAS_WIDTH)
        row = ["-"] * _DAY_CANVAS_WIDTH
        for h in range(25):
            hc = _col_for_seconds_in_day(h * 3600, _DAY_CANVAS_WIDTH)
            if 0 <= hc < _DAY_CANVAS_WIDTH:
                row[hc] = "|"
        if 0 <= col < _DAY_CANVAS_WIDTH:
            row[col] = "o"
        label = f"{key} {sub}"[:18].ljust(18)
        lines.append(
            f"  {label}|{''.join(row)}| {sec}s {_fmt_clock(dt)}"
        )
    return lines


def _render_horizontal_timeline(events: List[Tuple[str, datetime, str]]) -> List[str]:
    if not events:
        return ["【横向时序图】24小时制 | 无事件"]
    return [
        "【横向时序图】24小时制 | 横轴精确到秒 | 24条时刻横线 + 事件纵轴",
        "",
        *_render_hour_lines(events),
        *_render_event_rows(events),
        "",
    ]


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
    session_enter_at: Optional[datetime] = None,
    layout: Optional[str] = None,
) -> Iterator[DailyTimelineRecord]:
    lay = resolve_timeline_layout(layout)
    layout_token = _LAYOUT.set(lay)
    rec = DailyTimelineRecord(
        device_id=device_id,
        account_id=account_id,
        room_id=room_id,
        path=path,
        continuation=continuation,
    )
    hist = session_enter_at if session_enter_at is not None else pool_enter_at
    if hist is not None:
        rec.session_enter_at = hist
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
        _LAYOUT.reset(layout_token)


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


def note_room_exit(
    *,
    account_id: str = "",
    room_id: str = "",
    device_id: str = "",
    when: Optional[datetime] = None,
    log_dir: Optional[Path] = None,
) -> None:
    """``live_room_outside_coordinate`` 点击时刻写入甘特图（红色退房）。"""
    if not timeline_enabled() or resolve_timeline_layout() != "gantt":
        return
    from wechat_channel_live.timeline_gantt import (
        GanttTimelineEvent,
        append_events_and_refresh_html,
    )

    at = when or _now()
    try:
        append_events_and_refresh_html(
            timeline_log_dir(log_dir),
            at.date().isoformat(),
            [
                GanttTimelineEvent(
                    event="exit",
                    at=at,
                    account_id=account_id,
                    room_id=room_id,
                    device_id=device_id,
                )
            ],
        )
    except Exception as e:
        logger.warning("[timeline] 甘特图退房写入失败: %s", e)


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


def note_sent(
    *,
    text: Optional[str] = None,
    behavior_kind: str = "",
    **kwargs: Any,
) -> None:
    rec = _ACTIVE.get()
    if rec is not None:
        rec.mark_sent(text=text, behavior_kind=behavior_kind, **kwargs)
