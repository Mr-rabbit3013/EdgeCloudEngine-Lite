# -*- coding: utf-8 -*-
"""生成 30 分钟内 30 次弹幕 + 进房/ABC 混色 demo。"""
from datetime import datetime, timedelta
from pathlib import Path

from wechat_channel_live.timeline_gantt import GanttTimelineEvent, render_daily_gantt_html

timeline_dir = Path("logs/wechat_channel_live/timeline")
day = "2026-06-03"
start = datetime(2026, 6, 3, 14, 0, 0)
behaviors = ("behavior_a", "behavior_b", "behavior_c")
events: list[GanttTimelineEvent] = []

events.append(
    GanttTimelineEvent(
        event="enter",
        at=start + timedelta(seconds=15),
        device_id="emulator-5554",
        account_id="wx_001",
        room_id="sph123",
        path="cold_enter",
    )
)
events.append(
    GanttTimelineEvent(
        event="enter",
        at=start + timedelta(minutes=12, seconds=20),
        device_id="emulator-5554",
        account_id="wx_003",
        room_id="sph123",
        path="cold_enter",
    )
)

for i in range(30):
    sent = start + timedelta(minutes=i, seconds=(i * 7) % 50)
    events.append(
        GanttTimelineEvent(
            event="send",
            at=sent,
            behavior=behaviors[i % 3],
            device_id="emulator-5554",
            account_id=f"wx_{i % 5 + 1:03d}",
            room_id="sph123",
            path="continuation" if i else "cold_enter",
            text=f"弹幕#{i + 1:02d}",
        )
    )

html = render_daily_gantt_html(day, events)
out = timeline_dir / "timeline_2026-06-03_gantt_30in30min_sample.html"
out.parent.mkdir(parents=True, exist_ok=True)
out.write_text(html, encoding="utf-8")
print(out.resolve())
