# -*- coding: utf-8 -*-
"""行为 A、需求评分、调度相关的可配置参数。"""

from __future__ import annotations

from dataclasses import dataclass, field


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

    participation_probability_base: float = 0.35
    participation_probability_max: float = 0.85
    demand_score_for_max_p: float = 100.0

    like_enabled: bool = True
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
class DemandScoreConfig:
    """
    Step1 需求评分：需求评分 = 评论率得分*w_c + 点赞率得分*w_l + 在线得分*w_u。

    参考值与业务文档一致时使用小数形式（例如近 5min 评论率均值 0.30% → ``C_avg=0.003``）。
    得分函数为「当前相对参考越低迷、得分越高」的平滑曲线（飞书分段表可后续替换 ``demand_scoring``）。
    """

    weight_comment: float = 0.5
    weight_like: float = 0.3
    weight_online: float = 0.2
    C_avg: float = 0.003
    L_avg: float = 0.005
    U_avg: float = 45.0
    score_gamma: float = 1.15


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
    socket_timeout_sec: float = 5.0
    # 从指标队列尾部扫描条数，取各 live_id 最新一条
    metrics_queue_scan_count: int = 200


@dataclass
class AccountPolicyConfig:
    """账号单场 / 当日 / 冷却等默认策略（与执行层、账号池字段对齐）。"""

    # 单次在场时长上限（分钟）
    max_presence_minutes: int = 30
    # 单场发言条数上限
    max_messages_per_session: int = 5
    # 日发言总量上限（所有直播间合计）
    max_messages_per_day: int = 80
    # 退出后冷却（分钟）
    cooldown_after_exit_minutes: int = 10
    # 同一账号两次发言最小间隔（分钟）
    min_gap_between_messages_minutes: float = 1.5
