# -*- coding: utf-8 -*-
"""飞书风格甘特图 HTML（09:00~21:00，纵轴任务、横轴时间）。产出仅 ``.html``。"""

from __future__ import annotations

import html
import json
import threading
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

_GANTT_START_SEC = 9 * 3600
_GANTT_END_SEC = 21 * 3600
_GANTT_SPAN_SEC = _GANTT_END_SEC - _GANTT_START_SEC
_GANTT_TRACK_WIDTH = 84
_GANTT_LABEL_WIDTH = 20
_MILESTONE_BAR_LEN = 2

_HTML_LOCK = threading.Lock()
_HTML_HEADER_MARKER = "<!-- gantt-header -->"

_TASK_LABELS: Dict[str, str] = {
    "T0": "T0 调度分配",
    "①": "① 调度进房",
    "②③": "②③ 水军API",
    "④": "④ 发送弹幕",
    "_flow": "本场链路",
}


@dataclass(frozen=True)
class GanttTask:
    task_id: str
    label: str
    start: datetime
    end: datetime
    kind: str  # milestone | span
    sub: str = ""
    extra: str = ""


def _seconds_of_day(dt: datetime) -> int:
    return dt.hour * 3600 + dt.minute * 60 + dt.second


def _fmt_clock(dt: datetime) -> str:
    return dt.strftime("%H:%M:%S")


def _clamp_window_sec(sec: int) -> int:
    return max(_GANTT_START_SEC, min(_GANTT_END_SEC, sec))


def gantt_percent(dt: datetime) -> float:
    """在 09:00~21:00 窗口内的位置 0~100。"""
    rel = _clamp_window_sec(_seconds_of_day(dt)) - _GANTT_START_SEC
    return max(0.0, min(100.0, rel / _GANTT_SPAN_SEC * 100.0))


def _gantt_col(dt: datetime, width: int = _GANTT_TRACK_WIDTH) -> int:
    pct = gantt_percent(dt) / 100.0
    return max(0, min(width - 1, int(pct * (width - 1) + 0.5)))


def build_gantt_tasks(
    events: List[Tuple[str, datetime, str]],
) -> List[GanttTask]:
    if not events:
        return []
    ordered = sorted(events, key=lambda x: _seconds_of_day(x[1]))
    tasks: List[GanttTask] = []
    t0 = ordered[0][1]
    t1 = ordered[-1][1]
    if len(ordered) > 1 and _seconds_of_day(t1) > _seconds_of_day(t0):
        tasks.append(
            GanttTask(
                task_id="_flow",
                label=_TASK_LABELS["_flow"],
                start=t0,
                end=t1,
                kind="span",
                sub="T0→④",
            )
        )
    for key, dt, sub in ordered:
        label = _TASK_LABELS.get(key, f"{key} {sub}")
        tasks.append(
            GanttTask(
                task_id=key,
                label=label,
                start=dt,
                end=dt,
                kind="milestone",
                sub=sub,
                extra=_fmt_clock(dt),
            )
        )
    return tasks


def _draw_track_milestone(col: int, width: int, bar_len: int) -> List[str]:
    row = [" "] * width
    for i in range(bar_len):
        c = col + i
        if 0 <= c < width:
            row[c] = "#"
    return row


def _draw_track_span(col_start: int, col_end: int, width: int) -> List[str]:
    row = [" "] * width
    lo = max(0, min(col_start, col_end))
    hi = min(width - 1, max(col_start, col_end))
    for c in range(lo, hi + 1):
        row[c] = "=" if c in (lo, hi) else "#"
    return row


def _hour_tick_row(width: int) -> Tuple[str, str]:
    """顶栏时刻标签 + 网格竖线行。"""
    hours = list(range(9, 22))
    grid = ["-"] * width
    for h in hours:
        dt = datetime(2000, 1, 1, h, 0, 0)
        c = _gantt_col(dt, width)
        if 0 <= c < width:
            grid[c] = "|"
    label_line = [" "] * width
    for h in hours:
        c = _gantt_col(datetime(2000, 1, 1, h, 0, 0), width)
        tag = f"{h:02d}"
        for i, ch in enumerate(tag):
            if 0 <= c + i < width:
                label_line[c + i] = ch
    return "".join(label_line), "".join(grid)


def render_gantt_text(
    events: List[Tuple[str, datetime, str]],
    *,
    meta_line: str = "",
) -> List[str]:
    tasks = build_gantt_tasks(events)
    if not tasks:
        return ["【甘特图】09:00 ~ 21:00 | 无事件"]

    hour_labels, grid_line = _hour_tick_row(_GANTT_TRACK_WIDTH)
    lines: List[str] = [
        "【甘特图】09:00 ~ 21:00 | 纵轴=任务 | 横轴=时间(类飞书甘特)",
    ]
    if meta_line:
        lines.append(f"  {meta_line}")
    lines.extend(
        [
            "",
            f"  {'任务':<{_GANTT_LABEL_WIDTH}}|{hour_labels}|",
            f"  {'':<{_GANTT_LABEL_WIDTH}}|{grid_line}|  <- 整点竖线",
            f"  {'-' * _GANTT_LABEL_WIDTH}+{'-' * _GANTT_TRACK_WIDTH}+",
        ]
    )
    for task in tasks:
        if task.kind == "span":
            row = _draw_track_span(
                _gantt_col(task.start),
                _gantt_col(task.end),
                _GANTT_TRACK_WIDTH,
            )
            tail = f" {_fmt_clock(task.start)} ~ {_fmt_clock(task.end)}"
        else:
            col = _gantt_col(task.start)
            row = _draw_track_milestone(col, _GANTT_TRACK_WIDTH, _MILESTONE_BAR_LEN)
            tail = f" {task.extra} {task.sub}"
        name = task.label[:_GANTT_LABEL_WIDTH].ljust(_GANTT_LABEL_WIDTH)
        lines.append(f"  {name}|{''.join(row)}|{tail}")
    lines.append("")
    return lines


def _gantt_html_tasks(tasks: List[GanttTask]) -> str:
    rows: List[str] = []
    for task in tasks:
        if task.kind == "span":
            left = gantt_percent(task.start)
            right = gantt_percent(task.end)
            width = max(0.8, right - left)
            bar = (
                f'<div class="bar span" style="left:{left:.2f}%;width:{width:.2f}%" '
                f'title="{html.escape(_fmt_clock(task.start))} ~ {html.escape(_fmt_clock(task.end))}"></div>'
            )
        else:
            left = gantt_percent(task.start)
            bar = (
                f'<div class="bar milestone" style="left:{left:.2f}%" '
                f'title="{html.escape(_fmt_clock(task.start))} {html.escape(task.sub)}"></div>'
            )
        rows.append(
            f'<div class="row">'
            f'<div class="label">{html.escape(task.label)}</div>'
            f'<div class="track">{bar}</div>'
            f'<div class="time">{html.escape(_fmt_clock(task.start))}</div>'
            f"</div>"
        )
    return "\n".join(rows)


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
.record {{ background: #fff; border-radius: 8px; padding: 16px; margin-bottom: 16px;
  box-shadow: 0 1px 2px rgba(0,0,0,.06); }}
.record h3 {{ margin: 0 0 12px; font-size: 14px; font-weight: 600; }}
.gantt {{ width: 100%; }}
.hour-scale {{ display: grid; grid-template-columns: 160px 1fr 72px; margin-bottom: 4px;
  font-size: 11px; color: #8f959e; }}
.hour-scale .ticks {{ display: flex; justify-content: space-between; padding: 0 2px; }}
.row {{ display: grid; grid-template-columns: 160px 1fr 72px; align-items: center;
  min-height: 32px; border-bottom: 1px solid #eff0f1; }}
.label {{ font-size: 13px; padding-right: 8px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }}
.time {{ font-size: 12px; color: #646a73; text-align: right; }}
.track {{ position: relative; height: 24px; background: repeating-linear-gradient(
  to right, #f2f3f5 0, #f2f3f5 calc(100% / 12 - 1px), #e5e6eb calc(100% / 12 - 1px), #e5e6eb calc(100% / 12));
  border-radius: 4px; }}
.bar {{ position: absolute; top: 5px; height: 14px; border-radius: 3px; }}
.bar.milestone {{ width: 10px; background: #3370ff; margin-left: -5px; }}
.bar.span {{ background: linear-gradient(90deg, #94bfff, #3370ff); opacity: 0.85; }}
.api {{ margin-top: 10px; font-size: 12px; color: #646a73; }}
</style>
</head>
<body>
{_HTML_HEADER_MARKER}
<h2>水军助手 · 事件时间戳</h2>
"""


def _gantt_html_footer() -> str:
    return "</body></html>"


def render_gantt_html_block(
    *,
    meta_line: str,
    events: List[Tuple[str, datetime, str]],
    api_text: str = "",
    api_tag: str = "",
    api_response: Optional[Dict[str, Any]] = None,
) -> str:
    tasks = build_gantt_tasks(events)
    hours = "".join(f"<span>{h:02d}:00</span>" for h in range(9, 22))
    api_block = ""
    if api_text or api_response:
        resp = ""
        if api_response:
            resp = html.escape(json.dumps(api_response, ensure_ascii=False)[:500])
        api_block = (
            f'<div class="api">API: {html.escape(api_text)}'
            f'{(" tag=" + html.escape(api_tag)) if api_tag else ""}'
            f'{("<br/>" + resp) if resp else ""}</div>'
        )
    return f"""
<div class="record">
  <h3>{html.escape(meta_line)}</h3>
  <div class="gantt">
    <div class="hour-scale">
      <div></div>
      <div class="ticks">{hours}</div>
      <div></div>
    </div>
    {_gantt_html_tasks(tasks)}
  </div>
  {api_block}
</div>
"""


def daily_gantt_html_path(timeline_dir: Path, day_iso: str) -> Path:
    return timeline_dir / f"timeline_{day_iso}_gantt.html"


def append_gantt_html_record(
    path: Path,
    html_block: str,
) -> None:
    with _HTML_LOCK:
        path.parent.mkdir(parents=True, exist_ok=True)
        if not path.exists():
            path.write_text(_gantt_html_header(), encoding="utf-8")
        with path.open("a", encoding="utf-8") as f:
            f.write(html_block)
            if not html_block.endswith("\n"):
                f.write("\n")
