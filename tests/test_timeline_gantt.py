# -*- coding: utf-8 -*-

from __future__ import annotations

from datetime import datetime
from pathlib import Path

from wechat_channel_live.timeline_daily import DailyTimelineRecord
from wechat_channel_live.timeline_gantt import (
    GanttSendRecord,
    append_send_and_refresh_html,
    load_gantt_send_records,
    render_daily_gantt_html,
    send_minute_percent,
)


def test_send_minute_percent():
    assert send_minute_percent(datetime(2026, 6, 3, 9, 0, 0)) == 0.0
    assert send_minute_percent(datetime(2026, 6, 3, 21, 0, 0)) == 100.0
    p = send_minute_percent(datetime(2026, 6, 3, 15, 0, 0))
    assert 49.0 < p < 51.0


def test_daily_gantt_single_track_html():
    records = [
        GanttSendRecord(
            sent_at=datetime(2026, 6, 3, 14, 1, 48),
            account_id="wx_001",
            room_id="sph123",
            path="cold_enter",
            text="主播好",
        ),
        GanttSendRecord(
            sent_at=datetime(2026, 6, 3, 14, 8, 12),
            account_id="wx_001",
            room_id="sph123",
            path="continuation",
            text="说得对+1",
        ),
    ]
    html = render_daily_gantt_html("2026-06-03", records)
    assert "发送弹幕 2 次" in html
    assert "12 小时分段画布" in html
    assert html.count('class="hour-panel') == 12
    assert 'class="marker"' in html
    assert "T0 调度分配" not in html
    assert "主播好" in html
    assert html.count('class="marker"') == 2


def test_gantt_write_html_only(tmp_path: Path):
    rec = DailyTimelineRecord(device_id="d", account_id="a", room_id="r", path="cold_enter")
    rec.mark_scheduled(when=datetime(2026, 6, 3, 14, 0, 0))
    rec.mark_sent(when=datetime(2026, 6, 3, 14, 1, 48), text="hello")
    import wechat_channel_live.timeline_daily as td

    td._LAYOUT.set("gantt")
    out = rec.write_to_daily_file(log_dir=tmp_path)
    assert out is not None
    assert out.suffix == ".html"
    content = out.read_text(encoding="utf-8")
    assert "发送弹幕 1 次" in content
    assert "hello" in content

    rec2 = DailyTimelineRecord(device_id="d", account_id="b", room_id="r2", path="continuation")
    rec2.mark_sent(when=datetime(2026, 6, 3, 15, 0, 0), text="second")
    rec2.write_to_daily_file(log_dir=tmp_path)
    content2 = out.read_text(encoding="utf-8")
    assert "发送弹幕 2 次" in content2
    assert content2.count('class="marker"') == 2
    assert len(load_gantt_send_records(tmp_path / "timeline" / "timeline_2026-06-03_gantt.jsonl")) == 2
