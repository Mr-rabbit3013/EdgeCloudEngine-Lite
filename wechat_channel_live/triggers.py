# -*- coding: utf-8 -*-
"""行为 A 触发前置条件、参与概率 P。"""

from __future__ import annotations

import random
from dataclasses import dataclass

from wechat_channel_live.config import BehaviorAConfig
from wechat_channel_live.models import AccountHealth, BehaviorAContext


@dataclass
class TriggerCheck:
    ok: bool
    reason: str = ""


def participation_probability(cfg: BehaviorAConfig, demand_score: float) -> float:
    cap = max(cfg.demand_score_for_max_p, 1e-6)
    r = min(1.0, max(0.0, demand_score / cap))
    return cfg.participation_probability_base + (
        cfg.participation_probability_max - cfg.participation_probability_base
    ) * r


def preconditions_proactive_a(ctx: BehaviorAContext, cfg: BehaviorAConfig) -> TriggerCheck:
    acc = ctx.account
    room = ctx.room
    if not acc.enabled or acc.health != AccountHealth.NORMAL:
        return TriggerCheck(False, "account_not_available")
    if acc.messages_today >= acc.daily_message_cap:
        return TriggerCheck(False, "daily_cap")
    if acc.messages_this_session >= acc.session_message_cap:
        return TriggerCheck(False, "session_cap")
    if room.demand_score < cfg.min_demand_score_to_act:
        return TriggerCheck(False, "demand_score_low")
    if cfg.danmu_density_threshold > 0 and room.danmu_density_metric > cfg.danmu_density_threshold:
        return TriggerCheck(False, "danmu_not_sparse")
    if acc.seconds_since_last_message_global < cfg.recent_shuijun_speech_window_sec:
        return TriggerCheck(False, "recent_shuijun_speech")
    return TriggerCheck(True, "")


def roll_participate(cfg: BehaviorAConfig, demand_score: float, rng: random.Random | None = None) -> bool:
    r = rng or random
    p = participation_probability(cfg, demand_score)
    return r.random() < p
