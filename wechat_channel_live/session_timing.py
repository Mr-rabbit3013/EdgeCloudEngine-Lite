# -*- coding: utf-8 -*-
"""进场/发言/在场时长随机化采样。"""

from __future__ import annotations

import logging
import random
from typing import Optional

from wechat_channel_live.config import AccountPolicyConfig, BehaviorAConfig
from wechat_channel_live.models import AccountRuntimeSnapshot

logger = logging.getLogger(__name__)

_LOG = "[调度决策][时机]"


def sample_enter_delay_sec(
    behavior_cfg: BehaviorAConfig,
    rng: random.Random | None = None,
) -> float:
    """被分配后多久进入直播间（秒）。"""
    r = rng or random
    rz = behavior_cfg.randomization
    lo = float(rz.enter_delay_sec_min)
    hi = float(rz.enter_delay_sec_max)
    if hi <= lo:
        delay = lo
    else:
        delay = r.uniform(lo, hi)
    logger.info(
        "%s 进场延迟采样 %.1fs（范围 %g~%gs）",
        _LOG,
        delay,
        lo,
        hi,
    )
    return delay


def sample_first_speak_delay_sec(
    behavior_cfg: BehaviorAConfig,
    rng: random.Random | None = None,
) -> float:
    """进入直播间后首次发言延迟（秒）。"""
    r = rng or random
    rz = behavior_cfg.randomization
    lo = float(rz.first_speak_after_enter_sec_min)
    hi = float(rz.first_speak_after_enter_sec_max)
    if hi <= lo:
        delay = lo
    else:
        delay = r.uniform(lo, hi)
    logger.info(
        "%s 首次发言延迟采样 %.1fs（范围 %g~%gs）",
        _LOG,
        delay,
        lo,
        hi,
    )
    return delay


def max_presence_cap_sec(
    snap: AccountRuntimeSnapshot,
    policy: AccountPolicyConfig,
) -> int:
    """配置层面的在场时长上限（秒）。"""
    if policy.max_presence_sec is not None and policy.max_presence_sec > 0:
        return int(policy.max_presence_sec)
    cap_min = snap.max_presence_minutes or policy.max_presence_minutes
    return int(cap_min * 60)


def sample_presence_target_sec(
    snap: AccountRuntimeSnapshot,
    policy: AccountPolicyConfig,
    rng: random.Random | None = None,
) -> float:
    """
    实际在场目标时长：配置上限 × [ratio_min, ratio_max] 随机。

    默认 60%–100%。
    """
    r = rng or random
    cap_sec = float(max_presence_cap_sec(snap, policy))
    lo = float(policy.presence_target_ratio_min)
    hi = float(policy.presence_target_ratio_max)
    if hi < lo:
        hi = lo
    ratio = r.uniform(lo, hi)
    target = cap_sec * ratio
    logger.info(
        "%s 在场目标采样 %.0fs（上限=%.0fs × %.0f%%，范围 %.0f%%~%.0f%%）",
        _LOG,
        target,
        cap_sec,
        ratio * 100.0,
        lo * 100.0,
        hi * 100.0,
    )
    return target


def effective_presence_cap_sec(
    snap: AccountRuntimeSnapshot,
    policy: AccountPolicyConfig,
) -> tuple[Optional[float], str]:
    """退场判断用的实际上限（优先已采样的目标时长）。"""
    if (
        snap.session_presence_target_sec is not None
        and snap.session_presence_target_sec > 0
    ):
        sec = float(snap.session_presence_target_sec)
        return sec, f"{sec:.0f}s(目标)"
    cap_sec = max_presence_cap_sec(snap, policy)
    if policy.max_presence_sec is not None and policy.max_presence_sec > 0:
        return float(cap_sec), f"{cap_sec}s"
    cap_min = snap.max_presence_minutes or policy.max_presence_minutes
    return float(cap_sec), f"{cap_min}min"
