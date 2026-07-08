# -*- coding: utf-8 -*-
"""甘特图 HTML：07:00~次日02:30 每小时一块画布；进/退房/弹幕合并一条时间轴。"""

from __future__ import annotations

import html
import json
import threading
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

from wechat_channel_live.timeline_daily import (
    gantt_slot_duration_minutes,
    gantt_slot_start_minute,
    timeline_gantt_slot_starts,
    timeline_window_label,
    timeline_window_total_minutes,
)

_SLOT_TICK_MINUTES = (0, 10, 20, 30, 40, 50)

_HTML_LOCK = threading.Lock()
_HTML_HEADER_MARKER = "<!-- gantt-header -->"

_EVENT_ENTER = "enter"
_EVENT_EXIT = "exit"
_EVENT_SEND = "send"

_BEHAVIOR_CSS = {
    "behavior_a": "marker-send-a",
    "behavior_b": "marker-send-b",
    "behavior_c": "marker-send-c",
}


@dataclass
class GanttTimelineEvent:
    event: str  # enter | exit | send
    at: datetime
    device_id: str = ""
    account_id: str = ""
    room_id: str = ""
    path: str = ""
    text: str = ""
    tag: str = ""
    behavior: str = ""  # behavior_a | behavior_b | behavior_c（仅 send）

    def to_json(self) -> Dict[str, Any]:
        return {
            "event": self.event,
            "at": self.at.isoformat(),
            "device_id": self.device_id,
            "account_id": self.account_id,
            "room_id": self.room_id,
            "path": self.path,
            "text": self.text,
            "tag": self.tag,
            "behavior": self.behavior,
        }

    @classmethod
    def from_json(cls, raw: Dict[str, Any]) -> "GanttTimelineEvent":
        if "event" in raw:
            at_raw = raw.get("at") or ""
            at = datetime.fromisoformat(str(at_raw))
            if at.tzinfo is None:
                at = at.astimezone()
            event = str(raw.get("event") or _EVENT_SEND)
            show_copy = event == _EVENT_SEND
            return cls(
                event=event,
                at=at,
                device_id=str(raw.get("device_id") or ""),
                account_id=str(raw.get("account_id") or ""),
                room_id=str(raw.get("room_id") or ""),
                path=str(raw.get("path") or "") if show_copy else "",
                text=str(raw.get("text") or "") if show_copy else "",
                tag=str(raw.get("tag") or "") if show_copy else "",
                behavior=str(raw.get("behavior") or "behavior_a"),
            )
        # 兼容旧版：仅 sent_at 的弹幕记录
        sent_raw = raw.get("sent_at") or ""
        at = datetime.fromisoformat(str(sent_raw))
        if at.tzinfo is None:
            at = at.astimezone()
        return cls(
            event=_EVENT_SEND,
            at=at,
            device_id=str(raw.get("device_id") or ""),
            account_id=str(raw.get("account_id") or ""),
            room_id=str(raw.get("room_id") or ""),
            path=str(raw.get("path") or ""),
            text=str(raw.get("text") or ""),
            tag=str(raw.get("tag") or ""),
            behavior="behavior_a",
        )


# 兼容旧名
GanttSendRecord = GanttTimelineEvent


def _minute_of_day(dt: datetime) -> int:
    return dt.hour * 60 + dt.minute


def _seconds_of_day(dt: datetime) -> int:
    return dt.hour * 3600 + dt.minute * 60 + dt.second


def _fmt_clock(dt: datetime) -> str:
    return dt.strftime("%H:%M:%S")


def slot_start_minute(dt: datetime) -> Optional[int]:
    """小时画布起始分钟。"""
    return gantt_slot_start_minute(dt)


def percent_in_slot(dt: datetime, slot_start: int) -> float:
    duration_sec = gantt_slot_duration_minutes(slot_start) * 60
    rel = _seconds_of_day(dt) - slot_start * 60
    return max(0.0, min(100.0, rel / duration_sec * 100.0))


def send_minute_percent(dt: datetime) -> float:
    """兼容测试：营业窗口内位置。"""
    from wechat_channel_live.timeline_daily import _in_window, _minute_of_day, _WINDOW_START_MIN

    m = _minute_of_day(dt)
    if not _in_window(m):
        return 0.0
    total = timeline_window_total_minutes()
    if m >= _WINDOW_START_MIN:
        rel = m - _WINDOW_START_MIN
    else:
        rel = (24 * 60 - _WINDOW_START_MIN) + m
    return max(0.0, min(100.0, rel / total * 100.0))


def daily_gantt_html_path(timeline_dir: Path, day_iso: str) -> Path:
    return timeline_dir / f"timeline_{day_iso}_gantt.html"


def daily_gantt_data_path(timeline_dir: Path, day_iso: str) -> Path:
    return timeline_dir / f"timeline_{day_iso}_gantt.jsonl"


def load_gantt_events(data_path: Path) -> List[GanttTimelineEvent]:
    if not data_path.exists():
        return []
    events: List[GanttTimelineEvent] = []
    for line in data_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            events.append(GanttTimelineEvent.from_json(json.loads(line)))
        except (json.JSONDecodeError, ValueError, TypeError):
            continue
    events.sort(key=lambda e: e.at)
    return events


def load_gantt_send_records(data_path: Path) -> List[GanttTimelineEvent]:
    return [e for e in load_gantt_events(data_path) if e.event == _EVENT_SEND]


def _append_events(data_path: Path, items: List[GanttTimelineEvent]) -> None:
    data_path.parent.mkdir(parents=True, exist_ok=True)
    with data_path.open("a", encoding="utf-8") as f:
        for item in items:
            f.write(json.dumps(item.to_json(), ensure_ascii=False) + "\n")


def _slot_starts() -> List[int]:
    return timeline_gantt_slot_starts()


def _slot_count() -> int:
    return len(_slot_starts())


def _slot_label(slot_start: int) -> str:
    duration = gantt_slot_duration_minutes(slot_start)
    end = slot_start + duration
    eh, em = divmod(end, 60)
    sh, sm = divmod(slot_start, 60)
    return f"{sh:02d}:{sm:02d} ~ {eh:02d}:{em:02d}"


def _slot_tick_labels() -> str:
    return "".join(f"<span>:{m:02d}</span>" for m in _SLOT_TICK_MINUTES)


def _shows_copy(ev: GanttTimelineEvent) -> bool:
    return ev.event == _EVENT_SEND


def _marker_tip(ev: GanttTimelineEvent) -> str:
    if ev.event == _EVENT_ENTER:
        kind = "进入直播间"
    elif ev.event == _EVENT_EXIT:
        kind = "退出直播间"
    else:
        kind = {"behavior_a": "行为A", "behavior_b": "行为B", "behavior_c": "行为C"}.get(
            ev.behavior, "发送弹幕"
        )
    parts = [_fmt_clock(ev.at), kind, ev.account_id or "-", ev.room_id or "-"]
    if _shows_copy(ev) and ev.path:
        parts.append(ev.path)
    if _shows_copy(ev) and ev.text:
        parts.append(ev.text)
    return " | ".join(parts)


def _marker_class(ev: GanttTimelineEvent) -> str:
    if ev.event == _EVENT_ENTER:
        return "marker marker-enter"
    if ev.event == _EVENT_EXIT:
        return "marker marker-exit"
    beh = ev.behavior if ev.behavior in _BEHAVIOR_CSS else "behavior_a"
    return f"marker {_BEHAVIOR_CSS[beh]}"


def _render_track_markers(events: List[GanttTimelineEvent], slot_start: int) -> str:
    if not events:
        return '<span class="track-empty">—</span>'
    parts: List[str] = []
    for i, ev in enumerate(events):
        left = percent_in_slot(ev.at, slot_start)
        tip = html.escape(_marker_tip(ev))
        parts.append(
            f'<div class="{_marker_class(ev)}" style="left:{left:.4f}%" '
            f'title="{tip}" data-idx="{i}"></div>'
        )
    return "\n".join(parts)


def _group_by_slot(events: List[GanttTimelineEvent]) -> Dict[int, List[GanttTimelineEvent]]:
    grouped: Dict[int, List[GanttTimelineEvent]] = {s: [] for s in _slot_starts()}
    for ev in events:
        key = slot_start_minute(ev.at)
        if key is not None:
            grouped[key].append(ev)
    return grouped


def _render_slot_panels(events: List[GanttTimelineEvent]) -> str:
    grouped = _group_by_slot(events)
    panels: List[str] = []
    for slot_start in _slot_starts():
        slot_events = sorted(grouped[slot_start], key=lambda e: e.at)
        enters = [e for e in slot_events if e.event == _EVENT_ENTER]
        exits = [e for e in slot_events if e.event == _EVENT_EXIT]
        sends = [e for e in slot_events if e.event == _EVENT_SEND]
        total = len(slot_events)
        badge = (
            f'<span class="slot-count">{total} 次</span>'
            if total
            else '<span class="slot-count empty">0 次</span>'
        )
        sub = ""
        if enters or exits or sends:
            sub = (
                f'<span class="slot-sub">进房 {len(enters)} · '
                f"弹幕 {len(sends)} · 退房 {len(exits)}</span>"
            )
        panels.append(
            f'<div class="slot-panel{" has-events" if total else ""}">'
            f'<div class="slot-title">{_slot_label(slot_start)} {badge}{sub}</div>'
            f'<div class="slot-body">'
            f'<div class="minute-ticks">{_slot_tick_labels()}</div>'
            f'<div class="track merged-track">'
            f'{_render_track_markers(slot_events, slot_start)}'
            f"</div>"
            f"</div></div>"
        )
    return "\n".join(panels)


def _render_event_table(events: List[GanttTimelineEvent]) -> str:
    if not events:
        return ""
    rows: List[str] = []
    for ev in events:
        if ev.event == _EVENT_ENTER:
            kind = "进入直播间"
            beh = "-"
        elif ev.event == _EVENT_EXIT:
            kind = "退出直播间"
            beh = "-"
        else:
            kind = "发送弹幕"
            beh = {"behavior_a": "A", "behavior_b": "B", "behavior_c": "C"}.get(ev.behavior, "A")
        rows.append(
            "<tr>"
            f"<td>{html.escape(ev.at.strftime('%H:%M:%S'))}</td>"
            f"<td>{html.escape(kind)}</td>"
            f"<td>{html.escape(beh)}</td>"
            f"<td>{html.escape(ev.account_id or '-')}</td>"
            f"<td>{html.escape(ev.room_id or '-')}</td>"
            f"<td>{html.escape(ev.path or '-') if _shows_copy(ev) else '-'}</td>"
            f"<td>{html.escape(ev.text or '-') if _shows_copy(ev) else '-'}</td>"
            "</tr>"
        )
    return (
        '<table class="event-list">'
        "<thead><tr>"
        "<th>时刻</th><th>类型</th><th>行为</th><th>账号</th><th>直播间</th><th>path</th><th>文案</th>"
        "</tr></thead>"
        f"<tbody>{''.join(rows)}</tbody>"
        "</table>"
    )


def render_daily_gantt_html(day_iso: str, events: List[GanttTimelineEvent]) -> str:
    in_window = [e for e in events if slot_start_minute(e.at) is not None]
    outside = [e for e in events if slot_start_minute(e.at) is None]
    enter_n = sum(1 for e in in_window if e.event == _EVENT_ENTER)
    exit_n = sum(1 for e in in_window if e.event == _EVENT_EXIT)
    send_n = sum(1 for e in in_window if e.event == _EVENT_SEND)
    window_label = timeline_window_label()
    slot_n = _slot_count()
    body = f"""
<div class="day-card">
  <div class="day-meta">{html.escape(day_iso)} · 进房 {enter_n} 次 · 弹幕 {send_n} 次 · 退房 {exit_n} 次 · {slot_n} 个小时画布（{html.escape(window_label)}）</div>
  <div class="legend">
    <span><i class="dot enter"></i>进入直播间</span>
    <span><i class="dot exit"></i>退出直播间</span>
    <span><i class="dot send-a"></i>行为A 弹幕</span>
    <span><i class="dot send-b"></i>行为B 弹幕</span>
    <span><i class="dot send-c"></i>行为C 弹幕</span>
  </div>
  <div class="slot-grid">
    {_render_slot_panels(in_window)}
  </div>
  {_render_event_table(in_window)}
"""
    if outside:
        outside_rows = "".join(
            f"<li>{html.escape(e.at.strftime('%H:%M:%S'))} "
            f"{html.escape(e.event)} {html.escape(e.account_id)}</li>"
            for e in outside
        )
        body += (
            f'<div class="outside">窗口外（不在 {html.escape(window_label)}）：<ul>{outside_rows}</ul></div>'
        )
    body += "\n</div>\n"
    return _gantt_html_header() + body + _gantt_html_footer()


def _gantt_html_header() -> str:
    slot_n = _slot_count()
    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8"/>
<title>水军助手 · 时间画布</title>
<style>
* {{ box-sizing: border-box; }}
body {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, "PingFang SC", sans-serif;
  margin: 16px; background: #f5f6f7; color: #1f2329; }}
h2 {{ margin: 0 0 16px; font-size: 18px; font-weight: 600; }}
.day-card {{ background: #fff; border-radius: 8px; padding: 16px 20px 20px;
  box-shadow: 0 1px 2px rgba(0,0,0,.06); }}
.day-meta {{ font-size: 13px; color: #646a73; margin-bottom: 10px; }}
.legend {{ display: flex; flex-wrap: wrap; gap: 14px; font-size: 12px; color: #646a73; margin-bottom: 14px; }}
.legend .dot {{ display: inline-block; width: 10px; height: 10px; border-radius: 50%;
  margin-right: 5px; vertical-align: -1px; border: 2px solid #fff; box-shadow: 0 0 0 1px rgba(0,0,0,.08); }}
.legend .enter {{ background: #f54a45; }}
.legend .exit {{ background: #f54a45; border-radius: 2px; }}
.legend .send-a {{ background: #ff8800; }}
.legend .send-b {{ background: #fadc19; }}
.legend .send-c {{ background: #34c759; }}
.slot-grid {{ display: flex; flex-direction: column; gap: 8px; }}
.slot-panel {{ border: 1px solid #e5e6eb; border-radius: 6px; padding: 8px 12px 10px; background: #fafbfc; }}
.slot-panel.has-events {{ background: #fff; border-color: #c9cdd4; }}
.slot-title {{ font-size: 12px; font-weight: 600; color: #1f2329; margin-bottom: 6px; }}
.slot-count {{ font-size: 11px; font-weight: 500; color: #3370ff; margin-left: 6px; }}
.slot-count.empty {{ color: #bbbfc4; font-weight: 400; }}
.slot-sub {{ font-size: 11px; color: #8f959e; margin-left: 8px; font-weight: 400; }}
.slot-body {{ min-width: 0; }}
.minute-ticks {{ display: flex; justify-content: space-between; font-size: 10px; color: #8f959e;
  margin-bottom: 3px; padding: 0 1px; }}
.track {{ position: relative; border-radius: 4px; border: 1px solid #e5e6eb; }}
.merged-track {{ height: 28px;
  background: repeating-linear-gradient(to right,
    #f2f3f5 0, #f2f3f5 calc(100% / {slot_n} - 1px),
    #e5e6eb calc(100% / {slot_n} - 1px), #e5e6eb calc(100% / {slot_n}));
  margin-top: 2px; }}
.marker {{ position: absolute; top: 50%; width: 9px; height: 9px; margin-left: -4.5px; margin-top: -4.5px;
  border-radius: 50%; border: 2px solid #fff; box-shadow: 0 0 0 1px rgba(0,0,0,.1); cursor: default; }}
.marker:hover {{ transform: scale(1.2); z-index: 2; }}
.marker-enter {{ background: #f54a45; }}
.marker-exit {{ background: #f54a45; border-radius: 2px; }}
.marker-send-a {{ background: #ff8800; }}
.marker-send-b {{ background: #fadc19; }}
.marker-send-c {{ background: #34c759; }}
.track-empty {{ font-size: 11px; color: #c9cdd4; line-height: 22px; padding-left: 6px; }}
.event-list {{ width: 100%; margin-top: 16px; border-collapse: collapse; font-size: 12px; }}
.event-list th, .event-list td {{ border-bottom: 1px solid #eff0f1; padding: 7px 10px; text-align: left; }}
.event-list th {{ color: #646a73; font-weight: 500; background: #fafbfc; }}
.event-list tr:hover td {{ background: #f5f8ff; }}
.outside {{ margin-top: 12px; font-size: 12px; color: #8f959e; }}
.outside ul {{ margin: 6px 0 0; padding-left: 20px; }}
</style>
</head>
<body>
{_HTML_HEADER_MARKER}
<h2>水军助手 · 时间画布</h2>
"""


def _gantt_html_footer() -> str:
    return "</body></html>"


def append_events_and_refresh_html(
    timeline_dir: Path,
    day_iso: str,
    events: List[GanttTimelineEvent],
) -> Path:
    data_path = daily_gantt_data_path(timeline_dir, day_iso)
    html_path = daily_gantt_html_path(timeline_dir, day_iso)
    with _HTML_LOCK:
        _append_events(data_path, events)
        all_events = load_gantt_events(data_path)
        html_path.write_text(render_daily_gantt_html(day_iso, all_events), encoding="utf-8")
    return html_path


def append_send_and_refresh_html(
    timeline_dir: Path,
    day_iso: str,
    record: GanttTimelineEvent,
) -> Path:
    return append_events_and_refresh_html(timeline_dir, day_iso, [record])


def record_to_gantt_events(rec: Any) -> List[GanttTimelineEvent]:
    """从 ``DailyTimelineRecord`` 提取甘特图事件。"""
    from wechat_channel_live.timeline_daily import DailyTimelineRecord

    if not isinstance(rec, DailyTimelineRecord):
        return []
    base = dict(
        device_id=rec.device_id,
        account_id=rec.account_id,
        room_id=rec.room_id,
        path=rec.path,
        text=rec.resolved_text,
        tag=rec.water_tag,
    )
    out: List[GanttTimelineEvent] = []
    # pool_enter_at：live_room_card_coordinate 点击时刻
    if rec.pool_enter_at is not None:
        out.append(
            GanttTimelineEvent(
                event=_EVENT_ENTER,
                at=rec.pool_enter_at,
                device_id=rec.device_id,
                account_id=rec.account_id,
                room_id=rec.room_id,
            )
        )
    if rec.sent_at is not None:
        out.append(
            GanttTimelineEvent(
                event=_EVENT_SEND,
                at=rec.sent_at,
                behavior=rec.sent_behavior_kind or "behavior_a",
                **base,
            )
        )
    return out
