# -*- coding: utf-8 -*-
"""
Step1：直播间需求评分（0~100）。

与业务文档一致：
- 评论率 / 点赞率 / 在线人数均以行业参考均值 C_avg/L_avg/U_avg 为基准做分段评分；
- 当前值相对参考值越低，分项得分越高（互动/人气偏冷 → 水军需求更大）；
- 需求评分 = 评论率得分×w_c + 点赞率得分×w_l + 在线人数得分×w_u。
"""

from __future__ import annotations

import logging
import math
from typing import Dict, Sequence, Tuple

from wechat_channel_live.config import DemandScoreConfig, ScoreBand
from wechat_channel_live.interfaces import LiveMetricsSnapshot

logger = logging.getLogger(__name__)


def _ratio_vs_ref(current: float, ref: float) -> float:
    """当前值相对参考值的比例；ref<=0 时 current>0 视为远高于参考。"""
    if ref <= 0:
        return 0.0 if current <= 0 else float("inf")
    return max(0.0, current / ref)


def _segmented_score(ratio: float, bands: Sequence[ScoreBand]) -> Tuple[float, str]:
    """
    按文档分段表映射得分。

    bands 按 max_ratio 升序；取第一个满足 ratio <= max_ratio 的分段。
    """
    if not bands:
        return 0.0, "empty_bands"
    ordered = sorted(bands, key=lambda b: b.max_ratio)
    prev_max = 0.0
    for band in ordered:
        if ratio <= band.max_ratio:
            if math.isfinite(band.max_ratio):
                label = f"ratio≤{band.max_ratio:g}"
            else:
                label = f"ratio>{prev_max:g}"
            return band.score, label
        prev_max = band.max_ratio
    return ordered[-1].score, "fallback"


def component_score(current: float, ref: float, bands: Sequence[ScoreBand]) -> Tuple[float, float, str]:
    """返回 (得分, 相对参考比例, 分段标签)。"""
    ratio = _ratio_vs_ref(current, ref)
    score, label = _segmented_score(ratio, bands)
    return score, ratio, label


def compute_demand_score(metrics: LiveMetricsSnapshot, cfg: DemandScoreConfig | None = None) -> float:
    return demand_score_breakdown(metrics, cfg)["demand_score"]


def demand_score_breakdown(
    metrics: LiveMetricsSnapshot,
    cfg: DemandScoreConfig | None = None,
) -> Dict[str, float | str]:
    """返回需求评分及各分量，供调度决策日志使用。"""
    cfg = cfg or DemandScoreConfig()
    bands = cfg.score_bands

    s_c, r_c, band_c = component_score(metrics.comment_rate, cfg.C_avg, bands)
    s_l, r_l, band_l = component_score(metrics.like_rate, cfg.L_avg, bands)
    s_u, r_u, band_u = component_score(float(metrics.avg_online_users), cfg.U_avg, bands)

    w_sum = cfg.weight_comment + cfg.weight_like + cfg.weight_online
    if w_sum <= 0:
        return {
            "comments_5m": float(metrics.comments_5m),
            "likes_5m": float(metrics.likes_5m),
            "comment_rate": metrics.comment_rate,
            "like_rate": metrics.like_rate,
            "avg_online_users": float(metrics.avg_online_users),
            "ratio_comment": r_c,
            "ratio_like": r_l,
            "ratio_online": r_u,
            "band_comment": band_c,
            "band_like": band_l,
            "band_online": band_u,
            "score_comment": 0.0,
            "score_like": 0.0,
            "score_online": 0.0,
            "demand_score": 0.0,
        }

    demand = (s_c * cfg.weight_comment + s_l * cfg.weight_like + s_u * cfg.weight_online) / w_sum
    return {
        "comments_5m": float(metrics.comments_5m),
        "likes_5m": float(metrics.likes_5m),
        "comment_rate": metrics.comment_rate,
        "like_rate": metrics.like_rate,
        "avg_online_users": float(metrics.avg_online_users),
        "ratio_comment": r_c,
        "ratio_like": r_l,
        "ratio_online": r_u,
        "band_comment": band_c,
        "band_like": band_l,
        "band_online": band_u,
        "score_comment": s_c,
        "score_like": s_l,
        "score_online": s_u,
        "demand_score": demand,
    }


def log_demand_score_breakdown(
    *,
    live_id: str,
    room_name: str,
    breakdown: Dict[str, float | str],
    cfg: DemandScoreConfig | None = None,
) -> None:
    """输出 Step1 评论率/点赞率/在线人数分项得分及加权需求评分。"""
    cfg = cfg or DemandScoreConfig()
    w_sum = cfg.weight_comment + cfg.weight_like + cfg.weight_online
    if w_sum <= 0:
        logger.warning(
            "[调度决策][Step1] live_id=%s name=%s 权重之和为 0，跳过评分日志",
            live_id,
            room_name,
        )
        return

    s_c = float(breakdown["score_comment"])
    s_l = float(breakdown["score_like"])
    s_u = float(breakdown["score_online"])
    w_c = cfg.weight_comment / w_sum
    w_l = cfg.weight_like / w_sum
    w_u = cfg.weight_online / w_sum

    logger.info(
        "[调度决策][Step1][评论率得分] live_id=%s name=%s "
        "comments_5m=%.0f comment_rate=%.6f ref(C_avg)=%.6f ratio=%.4f band=%s score=%.2f weight=%.2f weighted=%.2f",
        live_id,
        room_name,
        float(breakdown["comments_5m"]),
        float(breakdown["comment_rate"]),
        cfg.C_avg,
        float(breakdown["ratio_comment"]),
        breakdown["band_comment"],
        s_c,
        cfg.weight_comment,
        s_c * w_c,
    )
    logger.info(
        "[调度决策][Step1][点赞率得分] live_id=%s name=%s "
        "likes_5m=%.0f like_rate=%.6f ref(L_avg)=%.6f ratio=%.4f band=%s score=%.2f weight=%.2f weighted=%.2f",
        live_id,
        room_name,
        float(breakdown["likes_5m"]),
        float(breakdown["like_rate"]),
        cfg.L_avg,
        float(breakdown["ratio_like"]),
        breakdown["band_like"],
        s_l,
        cfg.weight_like,
        s_l * w_l,
    )
    logger.info(
        "[调度决策][Step1][在线人数得分] live_id=%s name=%s "
        "avg_online=%.1f ref(U_avg)=%.1f ratio=%.4f band=%s score=%.2f weight=%.2f weighted=%.2f",
        live_id,
        room_name,
        float(breakdown["avg_online_users"]),
        cfg.U_avg,
        float(breakdown["ratio_online"]),
        breakdown["band_online"],
        s_u,
        cfg.weight_online,
        s_u * w_u,
    )
    logger.info(
        "[调度决策][Step1][需求评分] live_id=%s name=%s demand=%.2f "
        "(评论率%.2f×%.2f + 点赞率%.2f×%.2f + 在线%.2f×%.2f)",
        live_id,
        room_name,
        float(breakdown["demand_score"]),
        s_c,
        w_c,
        s_l,
        w_l,
        s_u,
        w_u,
    )
