# -*- coding: utf-8 -*-
"""24 小时刻度示意图渲染。"""

from __future__ import annotations

from datetime import datetime

from wechat_channel_live.timeline_daily import DailyTimelineRecord


def test_render_24h_and_zoom_bar():
    rec = DailyTimelineRecord(
        device_id="pixel_7a",
        account_id="acc_01",
        room_id="live_8821",
        path="cold_enter",
    )
    rec.mark_scheduled(
        when=datetime(2026, 6, 3, 14, 0, 0),
    )
    rec.mark_pool_enter(when=datetime(2026, 6, 3, 14, 1, 5))
    rec.mark_water_api_called(when=datetime(2026, 6, 3, 14, 1, 6))
    rec.mark_water_api_result(
        {"ok": True, "intent": "atmosphere", "replies": [{"text": "刚进来围观下"}]},
        text="刚进来围观下",
        tag="water_A:atmosphere",
    )
    rec.mark_sent(when=datetime(2026, 6, 3, 14, 1, 48))

    text = rec.render()
    assert "【12小时刻度】" in text
    assert "09:00 ~ 21:00" in text
    assert "14:00" in text
    assert "14:01" in text
    assert "00s" in text
    assert "05s" in text
    assert "06s" in text
    assert "48s" in text
    assert "T0" in text
    assert "④" in text
    assert "pool+API" in text
    assert "pool+enter" in text
    assert "调度分配" not in text
    assert "刚进来围观下" in text


def test_render_horizontal_timeline():
    from wechat_channel_live.timeline_daily import DailyTimelineRecord, timeline_scope

    with timeline_scope(
        device_id="d",
        account_id="a",
        room_id="r",
        layout="horizontal",
    ) as rec:
        rec.mark_scheduled(when=datetime(2026, 6, 3, 14, 0, 0))
        rec.mark_pool_enter(when=datetime(2026, 6, 3, 14, 1, 5))
        rec.mark_water_api_called(when=datetime(2026, 6, 3, 14, 1, 6))
        rec.mark_sent(when=datetime(2026, 6, 3, 14, 1, 48))
        text = rec.render()

    assert "【横向时序图】" in text
    assert "[24小时时刻线]" in text
    assert "[事件行]" in text
    assert "14:00 |" in text
    assert "50465s" in text or "14:01:05" in text
    assert "T0" not in text or "assign" in text
