# -*- coding: utf-8 -*-
"""行为 A、需求评分、调度相关的可配置参数。"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from typing import Any, Dict, List, Optional, Tuple


@dataclass
class BehaviorARandomizationConfig:
    """风控相关时间随机化（具体秒数由调用方在范围内采样）。"""

    enter_delay_sec_min: int = 0
    enter_delay_sec_max: int = 120
    first_speak_after_enter_sec_min: int = 0
    first_speak_after_enter_sec_max: int = 60
    speak_interval_sec_min_factor: float = 1.0
    speak_interval_sec_max_factor: float = 3.0
    exit_delay_sec_min: int = 0
    exit_delay_sec_max: int = 60


@dataclass
class BehaviorAConfig:
    """行为 A：主动发起氛围。"""

    min_demand_score_to_act: float = 0.0
    danmu_density_threshold: float = 0.0
    recent_shuijun_speech_window_sec: float = 12.0

    like_enabled: bool = False
    like_on_zero_like_rate_probability: float = 0.15
    follow_min_room_enter_count: int = 5
    follow_probability_after_threshold: float = 0.08
    share_min_room_enter_count: int = 5
    share_probability_after_threshold: float = 0.06

    prefer_text_over_meta_actions_weight: float = 0.72
    game_sense_interaction_enabled: bool = False

    same_phrase_room_cooldown_sec: float = 120.0
    cross_account_same_text_block_sec: float = 180.0
    min_interval_between_messages_sec: float = 45.0

    randomization: BehaviorARandomizationConfig = field(default_factory=BehaviorARandomizationConfig)


@dataclass
class BehaviorBRandomizationConfig:
    """行为 B 回复前延迟随机化。"""

    reply_delay_sec_min: float = 0.0
    reply_delay_sec_max: float = 3.0


@dataclass
class BehaviorBConfig:
    """行为 B：响应主播/弹幕话题。"""

    enabled: bool = True
    observation_window_sec_min: float = 8.0
    observation_window_sec_max: float = 15.0
    natural_reply_prob_factor: float = 0.5
    min_host_content_length: int = 1
    blocked_content_substrings: Tuple[str, ...] = ()
    natural_comment_event_types: Tuple[str, ...] = (
        "comment",
        "danmu",
        "user_comment",
        "live_comment",
        "audience_comment",
    )
    natural_reply_scan_count: int = 100
    min_interval_between_messages_sec: float = 45.0
    same_phrase_room_cooldown_sec: float = 120.0
    cross_account_same_text_block_sec: float = 180.0
    randomization: BehaviorBRandomizationConfig = field(default_factory=BehaviorBRandomizationConfig)


def parse_behavior_b_config(raw: Optional[Dict[str, Any]]) -> BehaviorBConfig:
    base = BehaviorBConfig()
    if not raw:
        return base
    rand_raw = raw.get("randomization") if isinstance(raw.get("randomization"), dict) else {}
    randomization = BehaviorBRandomizationConfig(
        reply_delay_sec_min=float(rand_raw.get("reply_delay_sec_min", 0.0)),
        reply_delay_sec_max=float(rand_raw.get("reply_delay_sec_max", 3.0)),
    )
    blocked = raw.get("blocked_content_substrings") or []
    event_types = raw.get("natural_comment_event_types") or base.natural_comment_event_types
    return BehaviorBConfig(
        enabled=bool(raw.get("enabled", True)),
        observation_window_sec_min=float(raw.get("observation_window_sec_min", 8.0)),
        observation_window_sec_max=float(raw.get("observation_window_sec_max", 15.0)),
        natural_reply_prob_factor=float(raw.get("natural_reply_prob_factor", 0.5)),
        min_host_content_length=int(raw.get("min_host_content_length", 1)),
        blocked_content_substrings=tuple(str(x) for x in blocked if x),
        natural_comment_event_types=tuple(str(x) for x in event_types if x),
        natural_reply_scan_count=int(raw.get("natural_reply_scan_count", 100)),
        min_interval_between_messages_sec=float(
            raw.get("min_interval_between_messages_sec", base.min_interval_between_messages_sec)
        ),
        same_phrase_room_cooldown_sec=float(
            raw.get("same_phrase_room_cooldown_sec", base.same_phrase_room_cooldown_sec)
        ),
        cross_account_same_text_block_sec=float(
            raw.get("cross_account_same_text_block_sec", base.cross_account_same_text_block_sec)
        ),
        randomization=randomization,
    )


@dataclass
class BehaviorCRandomizationConfig:
    """行为 C 回复前延迟随机化。"""

    reply_delay_sec_min: float = 0.0
    reply_delay_sec_max: float = 3.0


@dataclass
class BehaviorCConfig:
    """行为 C：响应自然用户弹幕。"""

    enabled: bool = True
    min_comment_content_length: int = 1
    blocked_content_substrings: Tuple[str, ...] = ()
    natural_comment_event_types: Tuple[str, ...] = (
        "comment",
        "danmu",
        "user_comment",
        "live_comment",
        "audience_comment",
    )
    min_interval_between_messages_sec: float = 45.0
    same_phrase_room_cooldown_sec: float = 120.0
    cross_account_same_text_block_sec: float = 180.0
    randomization: BehaviorCRandomizationConfig = field(default_factory=BehaviorCRandomizationConfig)


def parse_behavior_c_config(raw: Optional[Dict[str, Any]]) -> BehaviorCConfig:
    base = BehaviorCConfig()
    if not raw:
        return base
    rand_raw = raw.get("randomization") if isinstance(raw.get("randomization"), dict) else {}
    randomization = BehaviorCRandomizationConfig(
        reply_delay_sec_min=float(rand_raw.get("reply_delay_sec_min", 0.0)),
        reply_delay_sec_max=float(rand_raw.get("reply_delay_sec_max", 3.0)),
    )
    blocked = raw.get("blocked_content_substrings") or []
    event_types = raw.get("natural_comment_event_types") or base.natural_comment_event_types
    return BehaviorCConfig(
        enabled=bool(raw.get("enabled", True)),
        min_comment_content_length=int(raw.get("min_comment_content_length", 1)),
        blocked_content_substrings=tuple(str(x) for x in blocked if x),
        natural_comment_event_types=tuple(str(x) for x in event_types if x),
        min_interval_between_messages_sec=float(
            raw.get("min_interval_between_messages_sec", base.min_interval_between_messages_sec)
        ),
        same_phrase_room_cooldown_sec=float(
            raw.get("same_phrase_room_cooldown_sec", base.same_phrase_room_cooldown_sec)
        ),
        cross_account_same_text_block_sec=float(
            raw.get("cross_account_same_text_block_sec", base.cross_account_same_text_block_sec)
        ),
        randomization=randomization,
    )


@dataclass(frozen=True)
class ScoreBand:
    """以参考值为基准的分段：当前值/参考值 ≤ max_ratio 时取对应 score。"""

    max_ratio: float
    score: float


# 文档默认分段：≤50%→100，50%~80%→80，80%~100%→60，100%~120%→40，>120%→20
DEFAULT_DEMAND_SCORE_BANDS: Tuple[ScoreBand, ...] = (
    ScoreBand(max_ratio=0.5, score=100.0),
    ScoreBand(max_ratio=0.8, score=80.0),
    ScoreBand(max_ratio=1.0, score=60.0),
    ScoreBand(max_ratio=1.2, score=40.0),
    ScoreBand(max_ratio=float("inf"), score=20.0),
)


@dataclass(frozen=True)
class OnlineScoreBand:
    """
    在线人数得分分段：``onlineWatchUv < U_avg × max_u_avg_ratio`` 时取对应 score。

    按 ``max_u_avg_ratio`` 升序配置；末档 ``max_u_avg_ratio=null`` 表示
    ``onlineWatchUv >= U_avg × 上一档倍数``（通常为 0 分）。
    """

    max_u_avg_ratio: float
    score: float


# 文档默认：<0.3→100，[0.3,0.7)→70，[0.7,1.3)→35，[1.3,2)→10，≥2→0
DEFAULT_ONLINE_SCORE_BANDS: Tuple[OnlineScoreBand, ...] = (
    OnlineScoreBand(max_u_avg_ratio=0.3, score=100.0),
    OnlineScoreBand(max_u_avg_ratio=0.7, score=70.0),
    OnlineScoreBand(max_u_avg_ratio=1.3, score=35.0),
    OnlineScoreBand(max_u_avg_ratio=2.0, score=10.0),
    OnlineScoreBand(max_u_avg_ratio=float("inf"), score=0.0),
)


@dataclass(frozen=True)
class LikeScoreBand:
    """
    点赞用户率得分分段（``like_user_rate > 0`` 时）：

    取第一个满足 ``like_user_rate <= L_avg × max_l_avg_ratio`` 的分段；
    末档 ``max_l_avg_ratio=null`` 表示 ``> L_avg × 上一档倍数``（通常为 0 分）。
    ``like_user_rate == 0`` 时固定 100 分（由 ``like_user_rate_score`` 处理，不读表）。
    """

    max_l_avg_ratio: float
    score: float


@dataclass(frozen=True)
class CommentScoreBand:
    """
    评论用户率得分分段（``comment_user_rate > 0`` 时）：

    取第一个满足 ``comment_user_rate <= C_avg × max_c_avg_ratio`` 的分段；
    末档 ``max_c_avg_ratio=null`` 表示 ``> C_avg × 上一档倍数``（通常为 0 分）。
    ``comment_user_rate == 0`` 时固定 100 分。
    """

    max_c_avg_ratio: float
    score: float


# 文档默认：=0→100；(0,0.5C]→80；(0.5C,C]→50；(C,2C]→20；>2C→0
DEFAULT_COMMENT_SCORE_BANDS: Tuple[CommentScoreBand, ...] = (
    CommentScoreBand(max_c_avg_ratio=0.5, score=80.0),
    CommentScoreBand(max_c_avg_ratio=1.0, score=50.0),
    CommentScoreBand(max_c_avg_ratio=2.0, score=20.0),
    CommentScoreBand(max_c_avg_ratio=float("inf"), score=0.0),
)


# 文档默认：=0→100；(0,0.5L]→80；(0.5L,L]→50；(L,2L]→20；>2L→0
DEFAULT_LIKE_SCORE_BANDS: Tuple[LikeScoreBand, ...] = (
    LikeScoreBand(max_l_avg_ratio=0.5, score=80.0),
    LikeScoreBand(max_l_avg_ratio=1.0, score=50.0),
    LikeScoreBand(max_l_avg_ratio=2.0, score=20.0),
    LikeScoreBand(max_l_avg_ratio=float("inf"), score=0.0),
)


@dataclass
class DemandScoreConfig:
    """
    Step1 需求评分（与业务文档一致）：

    - 评论率：仅 Redis ``comment_user_rate``，以 C_avg 与 ``comment_score_bands`` 绝对区间分段。
    - 点赞率：仅 Redis ``like_user_rate``，以 L_avg 与 ``like_score_bands`` 绝对区间分段。
    - 在线人数：仅 ``onlineWatchUv``，以 U_avg 与 ``online_score_bands`` 绝对区间分段。
    - 需求评分 = 评论率得分×weight_comment + 点赞率得分×weight_like + 在线人数得分×weight_online

    参考值示例：近 5min 评论率 0.10% → ``C_avg=0.001``；点赞率 0.10% → ``L_avg=0.001``；在线 5 人 → ``U_avg=5``。
    """

    weight_comment: float = 0.5
    weight_like: float = 0.3
    weight_online: float = 0.2
    C_avg: float = 0.001
    L_avg: float = 0.001
    U_avg: float = 5.0
    score_bands: Tuple[ScoreBand, ...] = DEFAULT_DEMAND_SCORE_BANDS
    comment_score_bands: Tuple[CommentScoreBand, ...] = DEFAULT_COMMENT_SCORE_BANDS
    online_score_bands: Tuple[OnlineScoreBand, ...] = DEFAULT_ONLINE_SCORE_BANDS
    like_score_bands: Tuple[LikeScoreBand, ...] = DEFAULT_LIKE_SCORE_BANDS


def _parse_online_score_bands(bands_in: Any, *, field_path: str) -> Tuple[OnlineScoreBand, ...]:
    if not isinstance(bands_in, list) or not bands_in:
        raise ValueError(f"{field_path} must be a non-empty list")
    parsed: List[OnlineScoreBand] = []
    for i, band in enumerate(bands_in):
        if not isinstance(band, dict):
            raise ValueError(f"{field_path}[{i}] must be an object")
        max_raw = band.get("max_u_avg_ratio")
        if max_raw is None:
            max_u = float("inf")
        else:
            max_u = float(max_raw)
        if "score" not in band:
            raise ValueError(f"{field_path}[{i}].score is required")
        parsed.append(OnlineScoreBand(max_u_avg_ratio=max_u, score=float(band["score"])))
    parsed.sort(key=lambda b: b.max_u_avg_ratio)
    return tuple(parsed)


def _parse_comment_score_bands(bands_in: Any, *, field_path: str) -> Tuple[CommentScoreBand, ...]:
    if not isinstance(bands_in, list) or not bands_in:
        raise ValueError(f"{field_path} must be a non-empty list")
    parsed: List[CommentScoreBand] = []
    for i, band in enumerate(bands_in):
        if not isinstance(band, dict):
            raise ValueError(f"{field_path}[{i}] must be an object")
        max_raw = band.get("max_c_avg_ratio")
        if max_raw is None:
            max_c = float("inf")
        else:
            max_c = float(max_raw)
        if "score" not in band:
            raise ValueError(f"{field_path}[{i}].score is required")
        parsed.append(CommentScoreBand(max_c_avg_ratio=max_c, score=float(band["score"])))
    parsed.sort(key=lambda b: b.max_c_avg_ratio)
    return tuple(parsed)


def _parse_like_score_bands(bands_in: Any, *, field_path: str) -> Tuple[LikeScoreBand, ...]:
    if not isinstance(bands_in, list) or not bands_in:
        raise ValueError(f"{field_path} must be a non-empty list")
    parsed: List[LikeScoreBand] = []
    for i, band in enumerate(bands_in):
        if not isinstance(band, dict):
            raise ValueError(f"{field_path}[{i}] must be an object")
        max_raw = band.get("max_l_avg_ratio")
        if max_raw is None:
            max_l = float("inf")
        else:
            max_l = float(max_raw)
        if "score" not in band:
            raise ValueError(f"{field_path}[{i}].score is required")
        parsed.append(LikeScoreBand(max_l_avg_ratio=max_l, score=float(band["score"])))
    parsed.sort(key=lambda b: b.max_l_avg_ratio)
    return tuple(parsed)


def parse_demand_score_config(raw: Optional[Dict[str, Any]]) -> DemandScoreConfig:
    """从 ``scheduling_config.json`` 的 ``demand_score`` 段解析评分参数。"""
    base = DemandScoreConfig()
    if not raw:
        return base

    kwargs: Dict[str, Any] = {}
    if raw.get("weight_comment") is not None:
        kwargs["weight_comment"] = float(raw["weight_comment"])
    if raw.get("weight_like") is not None:
        kwargs["weight_like"] = float(raw["weight_like"])
    if raw.get("weight_online") is not None:
        kwargs["weight_online"] = float(raw["weight_online"])
    if raw.get("C_avg") is not None:
        kwargs["C_avg"] = float(raw["C_avg"])
    if raw.get("L_avg") is not None:
        kwargs["L_avg"] = float(raw["L_avg"])
    if raw.get("U_avg") is not None:
        kwargs["U_avg"] = float(raw["U_avg"])

    bands_in = raw.get("score_bands")
    if bands_in is not None:
        if not isinstance(bands_in, list) or not bands_in:
            raise ValueError("demand_score.score_bands must be a non-empty list")
        parsed_bands: List[ScoreBand] = []
        for i, band in enumerate(bands_in):
            if not isinstance(band, dict):
                raise ValueError(f"demand_score.score_bands[{i}] must be an object")
            max_ratio_raw = band.get("max_ratio")
            if max_ratio_raw is None:
                max_ratio = float("inf")
            else:
                max_ratio = float(max_ratio_raw)
            if "score" not in band:
                raise ValueError(f"demand_score.score_bands[{i}].score is required")
            parsed_bands.append(ScoreBand(max_ratio=max_ratio, score=float(band["score"])))
        parsed_bands.sort(key=lambda b: b.max_ratio)
        kwargs["score_bands"] = tuple(parsed_bands)

    online_bands_in = raw.get("online_score_bands")
    if online_bands_in is not None:
        kwargs["online_score_bands"] = _parse_online_score_bands(
            online_bands_in,
            field_path="demand_score.online_score_bands",
        )

    comment_bands_in = raw.get("comment_score_bands")
    if comment_bands_in is not None:
        kwargs["comment_score_bands"] = _parse_comment_score_bands(
            comment_bands_in,
            field_path="demand_score.comment_score_bands",
        )

    like_bands_in = raw.get("like_score_bands")
    if like_bands_in is not None:
        kwargs["like_score_bands"] = _parse_like_score_bands(
            like_bands_in,
            field_path="demand_score.like_score_bands",
        )

    return DemandScoreConfig(**kwargs)


@dataclass(frozen=True)
class SchedulingStrategyTier:
    """
    调度策略分段（文档 Step3 调度策略表）：

    - ``min_demand_score``：需求评分下限（含）
    - ``target_accounts``：``M`` | ``min_M_1`` | ``zero``
    - ``probability``：参与互动概率 P
    """

    min_demand_score: float
    target_accounts: str
    probability: float


# 文档默认：≥80→M/80%，60–79→M/65%，40–59→min(M,1)/50%，20–39→min(M,1)/25%，<20→0/0%
DEFAULT_SCHEDULING_STRATEGY_TIERS: Tuple[SchedulingStrategyTier, ...] = (
    SchedulingStrategyTier(min_demand_score=80.0, target_accounts="M", probability=0.70),
    SchedulingStrategyTier(min_demand_score=60.0, target_accounts="M", probability=0.55),
    SchedulingStrategyTier(min_demand_score=40.0, target_accounts="min_M_1", probability=0.40),
    SchedulingStrategyTier(min_demand_score=20.0, target_accounts="min_M_1", probability=0.15),
    SchedulingStrategyTier(min_demand_score=0.0, target_accounts="zero", probability=0.00),
)


@dataclass
class SchedulingStrategyConfig:
    """Step3 调度策略：按需求评分决定目标活跃账号数与参与概率 P。"""

    tiers: Tuple[SchedulingStrategyTier, ...] = DEFAULT_SCHEDULING_STRATEGY_TIERS


# 兼容旧命名
ParticipationProbabilityConfig = SchedulingStrategyConfig
ParticipationBand = SchedulingStrategyTier
DEFAULT_PARTICIPATION_BANDS = DEFAULT_SCHEDULING_STRATEGY_TIERS


def _target_accounts_from_mode(mode: str, max_accounts_per_room: int) -> int:
    m = max(0, int(max_accounts_per_room))
    if mode == "zero":
        return 0
    if mode == "min_M_1":
        return min(m, 1)
    if mode == "M":
        return m
    raise ValueError(f"unknown target_accounts mode: {mode!r}")


def resolve_scheduling_strategy(
    demand_score: float,
    max_accounts_per_room: int,
    cfg: SchedulingStrategyConfig | None = None,
) -> Tuple[int, float, str]:
    """按需求评分匹配调度策略，返回 (目标活跃数, P, 分段标签)。"""
    cfg = cfg or SchedulingStrategyConfig()
    score = max(0.0, float(demand_score))
    ordered = sorted(cfg.tiers, key=lambda t: t.min_demand_score, reverse=True)
    if not ordered:
        return 0, 0.0, "empty_tiers"

    for i, tier in enumerate(ordered):
        if score >= tier.min_demand_score:
            target = _target_accounts_from_mode(tier.target_accounts, max_accounts_per_room)
            p = max(0.0, min(1.0, tier.probability))
            if i == 0:
                label = f"≥{tier.min_demand_score:.0f}"
            elif tier.min_demand_score <= 0:
                prev = ordered[i - 1].min_demand_score
                label = f"<{prev:.0f}"
            else:
                hi = ordered[i - 1].min_demand_score - 1
                label = f"{tier.min_demand_score:.0f}–{hi:.0f}"
            return target, p, label

    fallback = ordered[-1]
    return (
        _target_accounts_from_mode(fallback.target_accounts, max_accounts_per_room),
        max(0.0, min(1.0, fallback.probability)),
        "fallback",
    )


def parse_scheduling_strategy_config(raw: Optional[Dict[str, Any]]) -> SchedulingStrategyConfig:
    """从 ``scheduling_strategy`` 或 ``participation_probability`` 段解析。"""
    base = SchedulingStrategyConfig()
    if not raw:
        return base

    tiers_in = raw.get("tiers")
    if tiers_in is None:
        return base
    if not isinstance(tiers_in, list) or not tiers_in:
        raise ValueError("scheduling_strategy.tiers must be a non-empty list")

    parsed: List[SchedulingStrategyTier] = []
    for i, tier in enumerate(tiers_in):
        if not isinstance(tier, dict):
            raise ValueError(f"scheduling_strategy.tiers[{i}] must be an object")
        if tier.get("min_demand_score") is None:
            raise ValueError(f"scheduling_strategy.tiers[{i}].min_demand_score is required")
        if tier.get("target_accounts") is None:
            raise ValueError(f"scheduling_strategy.tiers[{i}].target_accounts is required")
        if "probability" not in tier:
            raise ValueError(f"scheduling_strategy.tiers[{i}].probability is required")
        parsed.append(
            SchedulingStrategyTier(
                min_demand_score=float(tier["min_demand_score"]),
                target_accounts=str(tier["target_accounts"]),
                probability=float(tier["probability"]),
            )
        )
    parsed.sort(key=lambda t: t.min_demand_score, reverse=True)
    return SchedulingStrategyConfig(tiers=tuple(parsed))


def parse_participation_probability_config(raw: Optional[Dict[str, Any]]) -> SchedulingStrategyConfig:
    """兼容旧配置键 ``participation_probability``。"""
    return parse_scheduling_strategy_config(raw)


@dataclass
class SchedulerLoopConfig:
    """调度引擎轮询（独立后台服务时可使用）。"""

    # 调度判断周期，默认 5min
    interval_sec: float = 300.0
    # 单次调度等待可用账号的最长时间，默认 1min；超时仍无账号则本轮失败
    decision_timeout_sec: float = 60.0
    # 单直播间同时活跃水军上限 M，默认 2
    max_accounts_per_room: int = 2
    # 异常账号占比 ≥ 该阈值时 ``SchedulingCycleResult.abnormal_ratio_alert`` 为 True（可接钉钉等告警）
    abnormal_account_ratio_alert_threshold: float = 0.25


@dataclass
class RedisMetricsConfig:
    """调度打分用 Redis 连接与 key 约定（可被环境变量 / JSON 配置覆盖）。"""

    enabled: bool = True
    host: str = "192.168.105.222"
    port: int = 6379
    password: str = "autolive"
    db: int = 0
    # 伪代码 key：wechat:live:metrics:{room_id}
    key_template: str = "wechat:live:metrics:{room_id}"
    # hash | json
    storage: str = "hash"
    socket_timeout_sec: float = 5.0


@dataclass
class AutoLiveRedisConfig:
    """auto_live 业务 Redis：直播间 hash、指标队列、事件流 key 约定。"""

    enabled: bool = True
    host: str = "192.168.105.222"
    port: int = 6379
    password: str = "autolive"
    db: int = 0
    live_rooms_key: str = "auto_live:live_rooms"
    live_metrics_key: str = "auto_live:live_metrics"
    event_bus_key_template: str = "auto_live:bus:events:{live_id}"
    # 工程侧 topic payload（水军 API 入参来源）
    event_bus_topic_key_template: str = "auto_live:bus:events:{live_id}:topic"
    # 工程侧自然用户弹幕 payload（行为 C API 入参来源）
    event_bus_comment_key_template: str = "auto_live:bus:events:{live_id}:comment"
    socket_timeout_sec: float = 5.0
    # 从指标队列尾部扫描条数，取各 live_id 最新一条
    metrics_queue_scan_count: int = 200
    # 水军弹幕生成 API
    water_reply_url: str = "http://192.168.105.240:8822/api/v1/water/reply"
    water_reply_timeout_sec: float = 15.0


@dataclass
class AccountPolicyConfig:
    """账号单场 / 当日 / 冷却等默认策略（与执行层、账号池字段对齐）。"""

    # 单次在场时长上限（分钟）
    max_presence_minutes: int = 120
    # 单次在场时长上限（秒）；设置后优先于 max_presence_minutes（便于测试）
    max_presence_sec: Optional[int] = None
    # 单场发言条数上限
    max_messages_per_session: int = 24
    # 日发言总量上限（所有直播间合计）
    max_messages_per_day: int = 80
    # 退出后冷却（分钟）
    cooldown_after_exit_minutes: int = 10
    # 同一账号两次发言最小间隔（分钟）
    min_gap_between_messages_minutes: float = 1.5
    # 触发退场后错峰退出延迟（秒）
    exit_delay_sec_min: int = 0
    exit_delay_sec_max: int = 60
    # 实际在场目标 = max_presence × [min, max] 随机比例
    presence_target_ratio_min: float = 0.6
    presence_target_ratio_max: float = 1.0
    # 直播间需求分较进场下降超过该值时回收账号（与 scheduler_executor 对齐）
    demand_score_recycle_delta: float = 15.0


def parse_account_policy_config(raw: Optional[Dict[str, Any]]) -> AccountPolicyConfig:
    """从 ``scheduling_config.json`` 的 ``account_policy`` 段解析账号策略。"""
    base = AccountPolicyConfig()
    if not raw:
        return base
    kwargs: Dict[str, Any] = {}
    if raw.get("max_presence_minutes") is not None:
        kwargs["max_presence_minutes"] = max(1, int(raw["max_presence_minutes"]))
    if raw.get("max_presence_sec") is not None:
        kwargs["max_presence_sec"] = max(1, int(raw["max_presence_sec"]))
    if raw.get("max_messages_per_session") is not None:
        kwargs["max_messages_per_session"] = max(1, int(raw["max_messages_per_session"]))
    if raw.get("max_messages_per_day") is not None:
        kwargs["max_messages_per_day"] = max(1, int(raw["max_messages_per_day"]))
    if raw.get("cooldown_after_exit_minutes") is not None:
        kwargs["cooldown_after_exit_minutes"] = max(0, int(raw["cooldown_after_exit_minutes"]))
    if raw.get("min_gap_between_messages_minutes") is not None:
        kwargs["min_gap_between_messages_minutes"] = max(
            0.0, float(raw["min_gap_between_messages_minutes"])
        )
    if raw.get("exit_delay_sec_min") is not None:
        kwargs["exit_delay_sec_min"] = max(0, int(raw["exit_delay_sec_min"]))
    if raw.get("exit_delay_sec_max") is not None:
        kwargs["exit_delay_sec_max"] = max(0, int(raw["exit_delay_sec_max"]))
    if raw.get("presence_target_ratio_min") is not None:
        kwargs["presence_target_ratio_min"] = max(
            0.0, float(raw["presence_target_ratio_min"])
        )
    if raw.get("presence_target_ratio_max") is not None:
        kwargs["presence_target_ratio_max"] = max(
            0.0, float(raw["presence_target_ratio_max"])
        )
    if raw.get("demand_score_recycle_delta") is not None:
        kwargs["demand_score_recycle_delta"] = max(0.0, float(raw["demand_score_recycle_delta"]))
    cfg = AccountPolicyConfig(**kwargs)
    if cfg.exit_delay_sec_max < cfg.exit_delay_sec_min:
        cfg = replace(cfg, exit_delay_sec_max=cfg.exit_delay_sec_min)
    if cfg.presence_target_ratio_max < cfg.presence_target_ratio_min:
        cfg = replace(
            cfg,
            presence_target_ratio_max=cfg.presence_target_ratio_min,
        )
    return cfg
