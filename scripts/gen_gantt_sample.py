# -*- coding: utf-8 -*-
from datetime import datetime
from pathlib import Path

from wechat_channel_live.timeline_gantt import GanttTimelineEvent, render_daily_gantt_html

timeline_dir = Path("logs/wechat_channel_live/timeline")
events = [
    GanttTimelineEvent(
        event="enter", at=datetime(2026, 6, 3, 14, 1, 5),
        account_id="wx_001", room_id="sph123", path="cold_enter",
    ),
    GanttTimelineEvent(
        event="send", at=datetime(2026, 6, 3, 14, 1, 48), behavior="behavior_a",
        account_id="wx_001", room_id="sph123", text="主播好，来了来了",
    ),
    GanttTimelineEvent(
        event="send", at=datetime(2026, 6, 3, 14, 8, 12), behavior="behavior_b",
        account_id="wx_001", room_id="sph123", text="说得对+1",
    ),
    GanttTimelineEvent(
        event="enter", at=datetime(2026, 6, 3, 14, 15, 48),
        account_id="wx_002", room_id="sph456", path="cold_enter",
    ),
    GanttTimelineEvent(
        event="send", at=datetime(2026, 6, 3, 14, 16, 33), behavior="behavior_a",
        account_id="wx_002", room_id="sph456", text="这个产品不错",
    ),
    GanttTimelineEvent(
        event="send", at=datetime(2026, 6, 3, 14, 23, 1), behavior="behavior_c",
        account_id="wx_001", room_id="sph123", text="请问有优惠吗",
    ),
    GanttTimelineEvent(
        event="enter", at=datetime(2026, 6, 3, 15, 41, 10),
        account_id="wx_003", room_id="sph789", path="cold_enter",
    ),
    GanttTimelineEvent(
        event="send", at=datetime(2026, 6, 3, 15, 42, 18), behavior="behavior_a",
        account_id="wx_003", room_id="sph789", text="已下单",
    ),
    GanttTimelineEvent(
        event="exit", at=datetime(2026, 6, 3, 15, 55, 10),
        account_id="wx_003", room_id="sph789", device_id="emulator-5556",
    ),
]
html = render_daily_gantt_html("2026-06-03", events)
for name in ("timeline_2026-06-03_gantt_sample.html", "timeline_2026-06-03_gantt.html"):
    (timeline_dir / name).write_text(html, encoding="utf-8")
print(timeline_dir / "timeline_2026-06-03_gantt_sample.html")
