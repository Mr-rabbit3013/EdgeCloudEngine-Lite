# -*- coding: utf-8 -*-
"""
Step1：直播间需求评分（0~100）。

与业务文档一致：
- 评论率：Redis ``comment_user_rate``，以 C_avg 与 ``comment_score_bands`` 绝对区间分段；
- 点赞率：Redis ``like_user_rate``，以 L_avg 与 ``like_score_bands`` 绝对区间分段；
- 在线人数：Redis ``onlineWatchUv``，以 U_avg 与 ``online_score_bands`` 绝对区间分段；
- 需求评分 = 评论率得分×w_c + 点赞率得分×w_l + 在线人数得分×w_u。
"""

from __future__ import annotations

import logging
import math
from typing import Any, Dict, Sequence, Tuple

from wechat_channel_live.config import (
    CommentScoreBand,
    DemandScoreConfig,
    LikeScoreBand,
    OnlineScoreBand,
    ScoreBand,
)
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


def online_watch_uv_score(
    online_watch_uv: float,
    u_avg: float,
    bands: Sequence[OnlineScoreBand],
) -> Tuple[float, float, str]:
    """
    在线人数得分：``onlineWatchUv`` 与 ``U_avg``，按配置的 ``online_score_bands`` 映射。

    取第一个满足 ``onlineWatchUv < U_avg × max_u_avg_ratio`` 的分段；末档 ``max_u_avg_ratio=null``
    表示不低于上一档阈值（通常为 0 分）。
    """
    u = max(float(u_avg), 0.0)
    uv = max(0.0, float(online_watch_uv))
    ratio = (uv / u) if u > 0 else (0.0 if uv <= 0 else float("inf"))

    if u <= 0:
        return 0.0, ratio, "U_avg≤0"
    if not bands:
        return 0.0, ratio, "empty_online_bands"

    ordered = sorted(bands, key=lambda b: b.max_u_avg_ratio)
    prev_ratio = 0.0
    for band in ordered:
        if not math.isfinite(band.max_u_avg_ratio):
            label = f"≥U_avg×{prev_ratio:g}({u * prev_ratio:g})" if prev_ratio > 0 else "≥U_avg×?"
            return band.score, ratio, label
        threshold = u * band.max_u_avg_ratio
        if uv < threshold:
            if prev_ratio <= 0:
                label = f"<U_avg×{band.max_u_avg_ratio:g}({threshold:g})"
            else:
                label = f"[U_avg×{prev_ratio:g},{threshold:g})"
            return band.score, ratio, label
        prev_ratio = band.max_u_avg_ratio

    last = ordered[-1]
    return last.score, ratio, "fallback"


def _user_rate_vs_avg_score(
    rate: float,
    avg: float,
    bands: Sequence[Any],
    *,
    ratio_attr: str,
    avg_label: str,
    empty_bands_label: str,
) -> Tuple[float, float, str]:
    """评论/点赞用户率共用：=0→100；否则按 ``rate <= avg × max_ratio`` 分段。"""
    rate = max(0.0, float(rate))
    ref = max(float(avg), 0.0)
    ratio = (rate / ref) if ref > 0 else (0.0 if rate <= 0 else float("inf"))

    if rate == 0.0:
        return 100.0, ratio, "=0"
    if ref <= 0:
        return 0.0, ratio, f"{avg_label}≤0"
    if not bands:
        return 0.0, ratio, empty_bands_label

    ordered = sorted(
        (b for b in bands if math.isfinite(getattr(b, ratio_attr))),
        key=lambda b: getattr(b, ratio_attr),
    )
    tail = next((b for b in bands if not math.isfinite(getattr(b, ratio_attr))), None)

    prev_ratio = 0.0
    for band in ordered:
        mult = getattr(band, ratio_attr)
        threshold = ref * mult
        if rate <= threshold:
            if prev_ratio <= 0:
                label = f"(0,{avg_label}×{mult:g}]({threshold:g})"
            else:
                label = f"({avg_label}×{prev_ratio:g},{avg_label}×{mult:g}]({threshold:g})"
            return band.score, ratio, label
        prev_ratio = mult

    if tail is not None:
        label = f">{avg_label}×{prev_ratio:g}" if prev_ratio > 0 else f">{avg_label}×?"
        return tail.score, ratio, label

    last = ordered[-1] if ordered else None
    if last is None:
        return 0.0, ratio, "fallback"
    return last.score, ratio, "fallback"


def comment_user_rate_score(
    comment_user_rate: float,
    c_avg: float,
    bands: Sequence[CommentScoreBand],
) -> Tuple[float, float, str]:
    """评论用户率得分：``comment_user_rate`` 与 ``C_avg``，按 ``comment_score_bands`` 映射。"""
    return _user_rate_vs_avg_score(
        comment_user_rate,
        c_avg,
        bands,
        ratio_attr="max_c_avg_ratio",
        avg_label="C_avg",
        empty_bands_label="empty_comment_bands",
    )


def like_user_rate_score(
    like_user_rate: float,
    l_avg: float,
    bands: Sequence[LikeScoreBand],
) -> Tuple[float, float, str]:
    """点赞用户率得分：``like_user_rate`` 与 ``L_avg``，按 ``like_score_bands`` 映射。"""
    return _user_rate_vs_avg_score(
        like_user_rate,
        l_avg,
        bands,
        ratio_attr="max_l_avg_ratio",
        avg_label="L_avg",
        empty_bands_label="empty_like_bands",
    )


def compute_demand_score(metrics: LiveMetricsSnapshot, cfg: DemandScoreConfig | None = None) -> float:
    return demand_score_breakdown(metrics, cfg)["demand_score"]


def demand_score_breakdown(
    metrics: LiveMetricsSnapshot,
    cfg: DemandScoreConfig | None = None,
) -> Dict[str, float | str]:
    """返回需求评分及各分量，供调度决策日志使用。"""
    cfg = cfg or DemandScoreConfig()

    s_c, r_c, band_c = comment_user_rate_score(
        float(metrics.comment_user_rate),
        cfg.C_avg,
        cfg.comment_score_bands,
    )
    s_l, r_l, band_l = like_user_rate_score(
        float(metrics.like_user_rate),
        cfg.L_avg,
        cfg.like_score_bands,
    )
    s_u, r_u, band_u = online_watch_uv_score(
        float(metrics.avg_online_users),
        cfg.U_avg,
        cfg.online_score_bands,
    )

    w_sum = cfg.weight_comment + cfg.weight_like + cfg.weight_online
    if w_sum <= 0:
        return {
            "comments_5m": float(metrics.comments_5m),
            "likes_5m": float(metrics.likes_5m),
            "comment_rate": metrics.comment_user_rate,
            "comment_user_rate": metrics.comment_user_rate,
            "like_rate": metrics.like_user_rate,
            "like_user_rate": metrics.like_user_rate,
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
        "comment_rate": metrics.comment_user_rate,
        "comment_user_rate": metrics.comment_user_rate,
        "like_rate": metrics.like_user_rate,
        "like_user_rate": metrics.like_user_rate,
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
        "comment_user_rate=%.6f ref(C_avg)=%.6f rate/C_avg=%.4f band=%s score=%.2f weight=%.2f weighted=%.2f",
        live_id,
        room_name,
        float(breakdown["comment_user_rate"]),
        cfg.C_avg,
        float(breakdown["ratio_comment"]),
        breakdown["band_comment"],
        s_c,
        cfg.weight_comment,
        s_c * w_c,
    )
    logger.info(
        "[调度决策][Step1][点赞率得分] live_id=%s name=%s "
        "like_user_rate=%.6f ref(L_avg)=%.6f rate/L_avg=%.4f band=%s score=%.2f weight=%.2f weighted=%.2f",
        live_id,
        room_name,
        float(breakdown["like_user_rate"]),
        cfg.L_avg,
        float(breakdown["ratio_like"]),
        breakdown["band_like"],
        s_l,
        cfg.weight_like,
        s_l * w_l,
    )
    logger.info(
        "[调度决策][Step1][在线人数得分] live_id=%s name=%s "
        "onlineWatchUv=%.1f ref(U_avg)=%.1f uv/U_avg=%.4f band=%s score=%.2f weight=%.2f weighted=%.2f",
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
