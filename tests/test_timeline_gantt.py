# -*- coding: utf-8 -*-

from __future__ import annotations

from datetime import datetime
from pathlib import Path

from wechat_channel_live.timeline_daily import DailyTimelineRecord, note_room_exit
from wechat_channel_live.timeline_gantt import (
    GanttTimelineEvent,
    append_events_and_refresh_html,
    load_gantt_events,
    record_to_gantt_events,
    render_daily_gantt_html,
    send_minute_percent,
)


def test_send_minute_percent():
    assert send_minute_percent(datetime(2026, 6, 3, 7, 0, 0)) == 0.0
    assert send_minute_percent(datetime(2026, 6, 4, 2, 30, 0)) == 100.0


def test_daily_gantt_hour_merged_panels():
    events = [
        GanttTimelineEvent(
            event="enter",
            at=datetime(2026, 6, 3, 14, 1, 5),
            account_id="wx_001",
            room_id="sph123",
            path="cold_enter",
        ),
        GanttTimelineEvent(
            event="send",
            at=datetime(2026, 6, 3, 14, 1, 48),
            behavior="behavior_a",
            account_id="wx_001",
            text="主播好",
        ),
        GanttTimelineEvent(
            event="send",
            at=datetime(2026, 6, 3, 14, 8, 12),
            behavior="behavior_b",
            account_id="wx_001",
            text="说得对",
        ),
        GanttTimelineEvent(
            event="send",
            at=datetime(2026, 6, 3, 14, 16, 33),
            behavior="behavior_c",
            account_id="wx_002",
            text="不错",
        ),
    ]
    html = render_daily_gantt_html("2026-06-03", events)
    assert "个小时画布" in html
    assert "07:00~次日02:30" in html
    assert html.count('class="slot-panel') == 20
    assert html.count('class="track merged-track"') == 20
    assert "marker-enter" in html
    assert "marker-send-a" in html
    assert "marker-send-b" in html
    assert "marker-send-c" in html
    assert "进入直播间" in html
    assert "主播好" in html


def test_record_to_gantt_events():
    rec = DailyTimelineRecord(path="cold_enter", account_id="a", room_id="r")
    rec.mark_pool_enter(when=datetime(2026, 6, 3, 14, 1, 5))
    rec.mark_sent(when=datetime(2026, 6, 3, 14, 2, 0), text="hi", behavior_kind="behavior_b")
    evs = record_to_gantt_events(rec)
    assert len(evs) == 2
    assert evs[0].event == "enter"
    assert not evs[0].text
    assert evs[1].behavior == "behavior_b"
    assert evs[1].text == "hi"


def test_gantt_write_html_only(tmp_path: Path):
    rec = DailyTimelineRecord(
        device_id="d", account_id="a", room_id="r", path="cold_enter"
    )
    rec.mark_pool_enter(when=datetime(2026, 6, 3, 14, 1, 0))
    rec.mark_sent(
        when=datetime(2026, 6, 3, 14, 1, 48),
        text="hello",
        behavior_kind="behavior_a",
    )
    import wechat_channel_live.timeline_daily as td

    td._LAYOUT.set("gantt")
    out = rec.write_to_daily_file(log_dir=tmp_path)
    assert out is not None
    content = out.read_text(encoding="utf-8")
    assert "进房 1 次" in content
    assert "弹幕 1 次" in content
    assert "marker-enter" in content
    assert "marker-send-a" in content

    rec2 = DailyTimelineRecord(device_id="d", account_id="b", room_id="r2", path="continuation")
    rec2.mark_sent(
        when=datetime(2026, 6, 3, 15, 0, 0),
        text="second",
        behavior_kind="behavior_c",
    )
    rec2.write_to_daily_file(log_dir=tmp_path)
    content2 = out.read_text(encoding="utf-8")
    assert "弹幕 2 次" in content2
    assert "marker-send-c" in content2
    assert len(load_gantt_events(tmp_path / "timeline" / "timeline_2026-06-03_gantt.jsonl")) == 3


def test_enter_exit_no_copy_in_json():
    raw_enter = {
        "event": "enter",
        "at": "2026-06-03T14:01:05",
        "account_id": "a",
        "text": "不应显示",
        "path": "cold_enter",
    }
    raw_exit = {
        "event": "exit",
        "at": "2026-06-03T15:55:10",
        "account_id": "a",
        "text": "不应显示",
    }
    from wechat_channel_live.timeline_gantt import GanttTimelineEvent

    assert not GanttTimelineEvent.from_json(raw_enter).text
    assert not GanttTimelineEvent.from_json(raw_exit).text


def test_note_room_exit(tmp_path: Path):
    import wechat_channel_live.timeline_daily as td

    td._LAYOUT.set("gantt")
    note_room_exit(
        account_id="wx_001",
        room_id="sph123",
        device_id="dev1",
        when=datetime(2026, 6, 3, 15, 50, 0),
        log_dir=tmp_path,
    )
    html = (tmp_path / "timeline" / "timeline_2026-06-03_gantt.html").read_text(encoding="utf-8")
    assert "退房 1 次" in html
    assert "marker-exit" in html
    assert "退出直播间" in html
