# -*- coding: utf-8 -*-
"""行为 B：响应主播/弹幕话题 — 决策与执行计划。"""

from __future__ import annotations

import random
from typing import Optional

from wechat_channel_live.behavior_a import BehaviorAActionKind, BehaviorAPlan
from wechat_channel_live.behavior_b_topic import BehaviorBTopicSnapshot
from wechat_channel_live.config import BehaviorBConfig, SchedulingStrategyConfig
from wechat_channel_live.dedup import PhraseCooldownBook
from wechat_channel_live.live_comment import LiveCommentRequest, LiveCommentScene, resolve_live_comment
from wechat_channel_live.models import BehaviorAContext
from wechat_channel_live.triggers import preconditions_reactive_b, roll_participate


class BehaviorBEngine:
    """主播话题接话：观察窗口结束后按 P（自然用户已响应则减半）独立掷骰。"""

    def __init__(
        self,
        cfg: BehaviorBConfig,
        phrase_book: Optional[PhraseCooldownBook] = None,
        participation_cfg: Optional[SchedulingStrategyConfig] = None,
        *,
        max_accounts_per_room: int = 2,
    ):
        self.cfg = cfg
        self.participation_cfg = participation_cfg or SchedulingStrategyConfig()
        self.max_accounts_per_room = max_accounts_per_room
        self.phrase_book = phrase_book or PhraseCooldownBook(
            same_phrase_room_cooldown_sec=cfg.same_phrase_room_cooldown_sec,
            cross_account_block_sec=cfg.cross_account_same_text_block_sec,
        )

    def maybe_plan(
        self,
        ctx: BehaviorAContext,
        *,
        topic: BehaviorBTopicSnapshot,
        skip_participation_roll: bool = False,
        participation_prob: Optional[float] = None,
        account_already_responded: bool = False,
        ignore_min_gap: bool = False,
        rng: random.Random | None = None,
    ) -> BehaviorAPlan:
        r = rng or random
        if not self.cfg.enabled:
            return BehaviorAPlan(BehaviorAActionKind.NONE, reason_trace="behavior_b_disabled")
        if account_already_responded:
            return BehaviorAPlan(BehaviorAActionKind.NONE, reason_trace="already_responded_to_topic")
        if not topic.ready:
            return BehaviorAPlan(
                BehaviorAActionKind.NONE,
                reason_trace=topic.reason or "topic_not_ready",
            )
        if not topic.content:
            return BehaviorAPlan(BehaviorAActionKind.NONE, reason_trace="no_host_topic_content")

        chk = preconditions_reactive_b(ctx, self.cfg, ignore_min_gap=ignore_min_gap)
        if not chk.ok:
            return BehaviorAPlan(BehaviorAActionKind.NONE, reason_trace=chk.reason)

        if not skip_participation_roll:
            effective_p = resolve_effective_participation_prob(
                ctx.room.demand_score,
                topic.has_natural_reply,
                cfg=self.cfg,
                participation_cfg=self.participation_cfg,
                participation_prob=participation_prob,
                max_accounts_per_room=self.max_accounts_per_room,
            )
            if effective_p <= 0 or r.random() >= effective_p:
                return BehaviorAPlan(
                    BehaviorAActionKind.NONE,
                    reason_trace="participation_roll_miss_b",
                )

        observation = {
            "has_natural_reply": topic.has_natural_reply,
            "natural_reply_count": 1 if topic.has_natural_reply else 0,
            "window_seconds": round(topic.window_seconds, 1),
        }
        comment = resolve_live_comment(
            LiveCommentRequest(
                scene=LiveCommentScene.HOST_TOPIC_REPLY,
                room_id=ctx.room.room_id,
                live_id=ctx.room.room_id,
                account_id=ctx.account.account_id,
                demand_score=ctx.room.demand_score,
                room_enter_count=ctx.account.room_enter_count,
                topic_content=topic.content,
                observation=observation,
                redis_payload=topic.redis_payload,
            ),
            phrase_book=self.phrase_book,
            rng=r,
        )
        if comment.skip or not comment.text:
            return BehaviorAPlan(BehaviorAActionKind.NONE, reason_trace="host_topic_reply_empty")

        delay = r.uniform(
            self.cfg.randomization.reply_delay_sec_min,
            self.cfg.randomization.reply_delay_sec_max,
        )
        trace = f"host_topic_reply:{comment.tag}"
        if topic.has_natural_reply:
            trace += ":natural_reply_halved_p"
        return BehaviorAPlan(
            BehaviorAActionKind.TEXT_COMMENT,
            text=comment.text,
            delay_before_execute_sec=delay,
            reason_trace=trace,
        )

    def confirm_text_used(self, room_id: str, text: str) -> None:
        self.phrase_book.mark_used(room_id, text)


def resolve_effective_participation_prob(
    demand_score: float,
    has_natural_reply: bool,
    *,
    cfg: BehaviorBConfig,
    participation_cfg: SchedulingStrategyConfig,
    participation_prob: Optional[float] = None,
    max_accounts_per_room: int = 2,
) -> float:
    from wechat_channel_live.triggers import resolve_participation_prob

    base = resolve_participation_prob(
        demand_score,
        participation_cfg=participation_cfg,
        participation_prob=participation_prob,
        max_accounts_per_room=max_accounts_per_room,
    )
    if has_natural_reply:
        return max(0.0, min(1.0, base * cfg.natural_reply_prob_factor))
    return base
