# -*- coding: utf-8 -*-
"""
Step1：直播间需求评分（0~100）。
当前实现：相对行业参考均值 C_avg/L_avg/U_avg 的「越低迷分越高」连续得分，权重可配。
若业务方有飞书分段表，可替换 _component_score 内部映射。
"""

from __future__ import annotations

import math

from wechat_channel_live.config import DemandScoreConfig
from wechat_channel_live.interfaces import LiveMetricsSnapshot


def _component_score(current: float, ref: float, gamma: float) -> float:
    """ref>0；current 相对 ref 越低得分越高，current>=ref 时得分趋近低位。"""
    if ref <= 0:
        return 50.0
    ratio = max(0.0, current / ref)
    s = 100.0 * math.exp(-gamma * ratio)
    return max(0.0, min(100.0, s))


def compute_demand_score(metrics: LiveMetricsSnapshot, cfg: DemandScoreConfig | None = None) -> float:
    cfg = cfg or DemandScoreConfig()
    s_c = _component_score(metrics.comment_rate, cfg.C_avg, cfg.score_gamma)
    s_l = _component_score(metrics.like_rate, cfg.L_avg, cfg.score_gamma)
    s_u = _component_score(float(metrics.avg_online_users), cfg.U_avg, cfg.score_gamma)
    w_sum = cfg.weight_comment + cfg.weight_like + cfg.weight_online
    if w_sum <= 0:
        return 0.0
    return (s_c * cfg.weight_comment + s_l * cfg.weight_like + s_u * cfg.weight_online) / w_sum
