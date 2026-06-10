# -*- coding: utf-8 -*-

from __future__ import annotations

from datetime import datetime
from pathlib import Path

from wechat_channel_live.timeline_daily import DailyTimelineRecord
from wechat_channel_live.timeline_gantt import build_gantt_tasks, render_gantt_html_block


def test_gantt_tasks_and_html():
    events = [
        ("T0", datetime(2026, 6, 3, 14, 0, 0), "assign"),
        ("①", datetime(2026, 6, 3, 14, 1, 5), "pool+enter"),
        ("②③", datetime(2026, 6, 3, 14, 1, 6), "pool+API"),
        ("④", datetime(2026, 6, 3, 14, 1, 48), "send"),
    ]
    tasks = build_gantt_tasks(events)
    assert any(t.task_id == "_flow" for t in tasks)
    assert len(tasks) == 5

    html = render_gantt_html_block(meta_line="sample", events=events)
    assert "本场链路" in html
    assert "T0 调度分配" in html
    assert 'class="bar span"' in html


def test_gantt_write_html_only(tmp_path: Path):
    rec = DailyTimelineRecord(device_id="d", account_id="a", room_id="r", path="cold_enter")
    rec.mark_scheduled(when=datetime(2026, 6, 3, 14, 0, 0))
    rec.mark_sent(when=datetime(2026, 6, 3, 14, 1, 48))
    import wechat_channel_live.timeline_daily as td

    td._LAYOUT.set("gantt")
    out = rec.write_to_daily_file(log_dir=tmp_path)
    assert out is not None
    assert out.suffix == ".html"
    assert out.name == "timeline_2026-06-03_gantt.html"
    content = out.read_text(encoding="utf-8")
    assert "本场链路" in content
    assert not list(tmp_path.glob("timeline_*_gantt.txt"))
