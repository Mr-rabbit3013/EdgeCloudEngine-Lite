# -*- coding: utf-8 -*-
"""行为 C：响应自然用户弹幕 — 决策与执行计划。"""

from __future__ import annotations

import random
from typing import Optional

from wechat_channel_live.behavior_a import BehaviorAActionKind, BehaviorAPlan
from wechat_channel_live.behavior_c_comment import BehaviorCCommentSnapshot
from wechat_channel_live.config import BehaviorCConfig, SchedulingStrategyConfig
from wechat_channel_live.dedup import PhraseCooldownBook
from wechat_channel_live.live_comment import LiveCommentRequest, LiveCommentScene, resolve_live_comment
from wechat_channel_live.models import BehaviorAContext
from wechat_channel_live.triggers import preconditions_reactive_b, resolve_participation_prob


class BehaviorCEngine:
    """自然用户弹幕后立即按 P 独立掷骰接话。"""

    def __init__(
        self,
        cfg: BehaviorCConfig,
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
        comment: BehaviorCCommentSnapshot,
        skip_participation_roll: bool = False,
        participation_prob: Optional[float] = None,
        account_already_responded: bool = False,
        ignore_min_gap: bool = False,
        rng: random.Random | None = None,
    ) -> BehaviorAPlan:
        r = rng or random
        if not self.cfg.enabled:
            return BehaviorAPlan(BehaviorAActionKind.NONE, reason_trace="behavior_c_disabled")
        if account_already_responded:
            return BehaviorAPlan(BehaviorAActionKind.NONE, reason_trace="already_responded_to_comment")
        if not comment.ready:
            return BehaviorAPlan(
                BehaviorAActionKind.NONE,
                reason_trace=comment.reason or "comment_not_ready",
            )
        if not comment.content:
            return BehaviorAPlan(BehaviorAActionKind.NONE, reason_trace="no_natural_comment_content")

        chk = preconditions_reactive_b(ctx, self.cfg, ignore_min_gap=ignore_min_gap)
        if not chk.ok:
            return BehaviorAPlan(BehaviorAActionKind.NONE, reason_trace=chk.reason)

        if not skip_participation_roll:
            effective_p = resolve_participation_prob(
                ctx.room.demand_score,
                participation_cfg=self.participation_cfg,
                participation_prob=participation_prob,
                max_accounts_per_room=self.max_accounts_per_room,
            )
            if effective_p <= 0 or r.random() >= effective_p:
                return BehaviorAPlan(
                    BehaviorAActionKind.NONE,
                    reason_trace="participation_roll_miss_c",
                )

        resolved = resolve_live_comment(
            LiveCommentRequest(
                scene=LiveCommentScene.NATURAL_COMMENT_REPLY,
                room_id=ctx.room.room_id,
                live_id=ctx.room.room_id,
                account_id=ctx.account.account_id,
                demand_score=ctx.room.demand_score,
                room_enter_count=ctx.account.room_enter_count,
                topic_content=comment.content,
                redis_payload=comment.redis_payload,
            ),
            phrase_book=self.phrase_book,
            rng=r,
        )
        if resolved.skip or not resolved.text:
            return BehaviorAPlan(BehaviorAActionKind.NONE, reason_trace="natural_comment_reply_empty")

        delay = r.uniform(
            self.cfg.randomization.reply_delay_sec_min,
            self.cfg.randomization.reply_delay_sec_max,
        )
        return BehaviorAPlan(
            BehaviorAActionKind.TEXT_COMMENT,
            text=resolved.text,
            delay_before_execute_sec=delay,
            reason_trace=f"natural_comment_reply:{resolved.tag}",
        )

    def confirm_text_used(self, room_id: str, text: str) -> None:
        self.phrase_book.mark_used(room_id, text)
