# -*- coding: utf-8 -*-
"""
[PLACEHOLDER] 数据采集层 — 视频号助手「数据大屏」近 5min 趋势（模块二 2.2）。

需求来源：PC 登录视频号助手 → 进入在播直播间 → 数据大屏。
本文件**不**实现浏览器/OCR 自动化；请在此处对接你们的采集服务，并填充
``LiveMetricsSnapshot`` 供 ``demand_scoring.compute_demand_score`` 使用。
"""

from __future__ import annotations

from wechat_channel_live.interfaces import LiveMetricsSnapshot


def fetch_live_metrics_placeholder(room_id: str) -> LiveMetricsSnapshot:
    """
    [PLACEHOLDER] 返回占位指标；生产环境请替换为真实采集逻辑。
    """
    return LiveMetricsSnapshot(
        room_id=room_id,
        avg_online_users=0.0,
        comments_5m=0,
        likes_5m=0,
        comment_rate=0.0,
        like_rate=0.0,
        heat_total=0.0,
        exposure_users=0,
        new_follows_5m=0,
    )
