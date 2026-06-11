# -*- coding: utf-8 -*-
"""甘特图 HTML：09:00~21:00 按小时 12 块画布，每块内分钟刻度，仅标记发送弹幕。"""

from __future__ import annotations

import html
import json
import threading
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

_WINDOW_HOURS = list(range(9, 21))  # 09~10 ... 20~21 共 12 段
_HOUR_TICK_MINUTES = (0, 10, 20, 30, 40, 50)

_HTML_LOCK = threading.Lock()
_HTML_HEADER_MARKER = "<!-- gantt-header -->"


@dataclass
class GanttSendRecord:
    sent_at: datetime
    device_id: str = ""
    account_id: str = ""
    room_id: str = ""
    path: str = ""
    text: str = ""
    tag: str = ""

    def to_json(self) -> Dict[str, Any]:
        return {
            "sent_at": self.sent_at.isoformat(),
            "device_id": self.device_id,
            "account_id": self.account_id,
            "room_id": self.room_id,
            "path": self.path,
            "text": self.text,
            "tag": self.tag,
        }

    @classmethod
    def from_json(cls, raw: Dict[str, Any]) -> "GanttSendRecord":
        sent_raw = raw.get("sent_at") or ""
        sent_at = datetime.fromisoformat(str(sent_raw))
        if sent_at.tzinfo is None:
            sent_at = sent_at.astimezone()
        return cls(
            sent_at=sent_at,
            device_id=str(raw.get("device_id") or ""),
            account_id=str(raw.get("account_id") or ""),
            room_id=str(raw.get("room_id") or ""),
            path=str(raw.get("path") or ""),
            text=str(raw.get("text") or ""),
            tag=str(raw.get("tag") or ""),
        )


def _minute_of_day(dt: datetime) -> int:
    return dt.hour * 60 + dt.minute


def _seconds_of_day(dt: datetime) -> int:
    return dt.hour * 3600 + dt.minute * 60 + dt.second


def _fmt_clock(dt: datetime) -> str:
    return dt.strftime("%H:%M:%S")


def _in_window(dt: datetime) -> bool:
    m = _minute_of_day(dt)
    return 9 * 60 <= m <= 21 * 60


def hour_canvas_key(dt: datetime) -> Optional[int]:
    """返回小时画布起始小时 9..20；21:00:00 归入 20~21 段。"""
    if not _in_window(dt):
        return None
    h = dt.hour
    if 9 <= h <= 20:
        return h
    if h == 21 and dt.minute == 0 and dt.second == 0:
        return 20
    return None


def send_percent_in_hour(dt: datetime) -> float:
    """当前小时内 0~100%（按秒）。"""
    sec_in_hour = dt.minute * 60 + dt.second
    if dt.hour == 21:
        return 100.0
    return max(0.0, min(100.0, sec_in_hour / 3600.0 * 100.0))


def send_minute_percent(dt: datetime) -> float:
    """兼容旧测试：全天窗口内位置。"""
    rel_min = (_seconds_of_day(dt) / 60.0) - 9 * 60
    rel_min = max(0.0, min(720.0, rel_min))
    return rel_min / 720.0 * 100.0


def daily_gantt_html_path(timeline_dir: Path, day_iso: str) -> Path:
    return timeline_dir / f"timeline_{day_iso}_gantt.html"


def daily_gantt_data_path(timeline_dir: Path, day_iso: str) -> Path:
    return timeline_dir / f"timeline_{day_iso}_gantt.jsonl"


def load_gantt_send_records(data_path: Path) -> List[GanttSendRecord]:
    if not data_path.exists():
        return []
    records: List[GanttSendRecord] = []
    for line in data_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            records.append(GanttSendRecord.from_json(json.loads(line)))
        except (json.JSONDecodeError, ValueError, TypeError):
            continue
    records.sort(key=lambda r: r.sent_at)
    return records


def _append_send_record(data_path: Path, record: GanttSendRecord) -> None:
    data_path.parent.mkdir(parents=True, exist_ok=True)
    with data_path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(record.to_json(), ensure_ascii=False) + "\n")


def _group_by_hour_canvas(records: List[GanttSendRecord]) -> Dict[int, List[GanttSendRecord]]:
    grouped: Dict[int, List[GanttSendRecord]] = {h: [] for h in _WINDOW_HOURS}
    for rec in records:
        key = hour_canvas_key(rec.sent_at)
        if key is not None:
            grouped[key].append(rec)
    return grouped


def _hour_tick_labels() -> str:
    return "".join(f"<span>:{m:02d}</span>" for m in _HOUR_TICK_MINUTES)


def _marker_tip(rec: GanttSendRecord) -> str:
    parts = [
        _fmt_clock(rec.sent_at),
        rec.account_id or "-",
        rec.room_id or "-",
        rec.path or "-",
    ]
    if rec.text:
        parts.append(rec.text)
    return " | ".join(parts)


def _render_hour_markers(records: List[GanttSendRecord]) -> str:
    if not records:
        return '<span class="track-empty">—</span>'
    markers: List[str] = []
    for i, rec in enumerate(records):
        left = send_percent_in_hour(rec.sent_at)
        tip = html.escape(_marker_tip(rec))
        markers.append(
            f'<div class="marker" style="left:{left:.4f}%" '
            f'title="{tip}" data-idx="{i}"></div>'
        )
    return "\n".join(markers)


def _render_hour_panels(records: List[GanttSendRecord]) -> str:
    grouped = _group_by_hour_canvas(records)
    panels: List[str] = []
    for h in _WINDOW_HOURS:
        hour_records = grouped[h]
        count = len(hour_records)
        count_badge = (
            f'<span class="hour-count">{count} 次</span>' if count else '<span class="hour-count empty">0 次</span>'
        )
        panels.append(
            f'<div class="hour-panel{" has-events" if count else ""}">'
            f'<div class="hour-title">{h:02d}:00 ~ {h + 1:02d}:00 {count_badge}</div>'
            f'<div class="hour-body">'
            f'<div class="minute-ticks">{_hour_tick_labels()}</div>'
            f'<div class="track">{_render_hour_markers(hour_records)}</div>'
            f"</div></div>"
        )
    return "\n".join(panels)


def _render_send_table(records: List[GanttSendRecord]) -> str:
    if not records:
        return ""
    rows: List[str] = []
    for rec in records:
        rows.append(
            "<tr>"
            f"<td>{html.escape(rec.sent_at.strftime('%H:%M:%S'))}</td>"
            f"<td>{html.escape(rec.account_id or '-')}</td>"
            f"<td>{html.escape(rec.room_id or '-')}</td>"
            f"<td>{html.escape(rec.path or '-')}</td>"
            f"<td>{html.escape(rec.text or '-')}</td>"
            "</tr>"
        )
    return (
        '<table class="send-list">'
        "<thead><tr>"
        "<th>发送时刻</th><th>账号</th><th>直播间</th><th>path</th><th>文案</th>"
        "</tr></thead>"
        f"<tbody>{''.join(rows)}</tbody>"
        "</table>"
    )


def render_daily_gantt_html(day_iso: str, records: List[GanttSendRecord]) -> str:
    in_window = [r for r in records if hour_canvas_key(r.sent_at) is not None]
    outside = [r for r in records if hour_canvas_key(r.sent_at) is None]
    count = len(records)
    body = f"""
<div class="day-card">
  <div class="day-meta">{html.escape(day_iso)} · 发送弹幕 {count} 次 · 12 小时分段画布（09:00~21:00）</div>
  <div class="hour-grid">
    {_render_hour_panels(in_window)}
  </div>
  {_render_send_table(records)}
"""
    if outside:
        outside_rows = "".join(
            f"<li>{html.escape(r.sent_at.strftime('%H:%M:%S'))} "
            f"{html.escape(r.account_id)} {html.escape(r.text or '')}</li>"
            for r in outside
        )
        body += (
            f'<div class="outside">窗口外发送（不在 09:00~21:00）：<ul>{outside_rows}</ul></div>'
        )
    body += "\n</div>\n"
    return _gantt_html_header() + body + _gantt_html_footer()


def _gantt_html_header() -> str:
    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8"/>
<title>水军助手 · 事件时间戳</title>
<style>
* {{ box-sizing: border-box; }}
body {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, "PingFang SC", sans-serif;
  margin: 16px; background: #f5f6f7; color: #1f2329; }}
h2 {{ margin: 0 0 16px; font-size: 18px; font-weight: 600; }}
.day-card {{ background: #fff; border-radius: 8px; padding: 16px 20px 20px;
  box-shadow: 0 1px 2px rgba(0,0,0,.06); }}
.day-meta {{ font-size: 13px; color: #646a73; margin-bottom: 14px; }}
.hour-grid {{ display: flex; flex-direction: column; gap: 10px; }}
.hour-panel {{ border: 1px solid #e5e6eb; border-radius: 6px; padding: 10px 12px 12px; background: #fafbfc; }}
.hour-panel.has-events {{ background: #fff; border-color: #c9cdd4; }}
.hour-title {{ font-size: 13px; font-weight: 600; color: #1f2329; margin-bottom: 6px; }}
.hour-count {{ font-size: 11px; font-weight: 500; color: #3370ff; margin-left: 6px; }}
.hour-count.empty {{ color: #bbbfc4; font-weight: 400; }}
.hour-body {{ min-width: 0; }}
.minute-ticks {{ display: flex; justify-content: space-between; font-size: 10px; color: #8f959e;
  margin-bottom: 4px; padding: 0 1px; }}
.track {{ position: relative; height: 28px; border-radius: 4px;
  background: repeating-linear-gradient(to right,
    #f2f3f5 0, #f2f3f5 calc(100% / 6 - 1px),
    #e5e6eb calc(100% / 6 - 1px), #e5e6eb calc(100% / 6));
  border: 1px solid #e5e6eb; }}
.marker {{ position: absolute; top: 50%; width: 9px; height: 9px; margin-left: -4.5px; margin-top: -4.5px;
  border-radius: 50%; background: #3370ff; border: 2px solid #fff;
  box-shadow: 0 0 0 1px #94bfff; cursor: default; }}
.marker:hover {{ background: #1456f0; transform: scale(1.2); z-index: 2; }}
.track-empty {{ font-size: 12px; color: #c9cdd4; line-height: 28px; padding-left: 6px; }}
.send-list {{ width: 100%; margin-top: 18px; border-collapse: collapse; font-size: 12px; }}
.send-list th, .send-list td {{ border-bottom: 1px solid #eff0f1; padding: 8px 10px; text-align: left; }}
.send-list th {{ color: #646a73; font-weight: 500; background: #fafbfc; }}
.send-list tr:hover td {{ background: #f5f8ff; }}
.outside {{ margin-top: 12px; font-size: 12px; color: #8f959e; }}
.outside ul {{ margin: 6px 0 0; padding-left: 20px; }}
</style>
</head>
<body>
{_HTML_HEADER_MARKER}
<h2>水军助手 · 事件时间戳</h2>
"""


def _gantt_html_footer() -> str:
    return "</body></html>"


def append_send_and_refresh_html(
    timeline_dir: Path,
    day_iso: str,
    record: GanttSendRecord,
) -> Path:
    """追加一条发送记录并整页重绘当日 HTML。"""
    data_path = daily_gantt_data_path(timeline_dir, day_iso)
    html_path = daily_gantt_html_path(timeline_dir, day_iso)
    with _HTML_LOCK:
        _append_send_record(data_path, record)
        records = load_gantt_send_records(data_path)
        html_path.write_text(render_daily_gantt_html(day_iso, records), encoding="utf-8")
    return html_path
