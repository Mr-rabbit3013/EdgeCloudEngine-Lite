# -*- coding: utf-8 -*-
"""行为 A：主动发起氛围 — 决策与执行计划。"""

# 测试提交

from __future__ import annotations

import random
from dataclasses import dataclass
from enum import Enum
from typing import Optional

from wechat_channel_live.config import BehaviorAConfig, SchedulingStrategyConfig
from wechat_channel_live.dedup import PhraseCooldownBook
from wechat_channel_live.models import (
    Account,
    AccountRuntimeSnapshot,
    BehaviorAContext,
    LiveRoom,
    LiveRoomRuntimeSnapshot,
)
from wechat_channel_live.live_comment import LiveCommentRequest, LiveCommentScene, resolve_live_comment
from wechat_channel_live.triggers import preconditions_proactive_a, roll_participate


class BehaviorAActionKind(str, Enum):
    NONE = "none"
    LIKE = "like"
    FOLLOW = "follow"
    SHARE = "share"
    TEXT_COMMENT = "text_comment"


@dataclass
class BehaviorAPlan:
    action: BehaviorAActionKind
    text: Optional[str] = None
    delay_before_execute_sec: float = 0.0
    reason_trace: str = ""


@dataclass
class BehaviorAExecuteResult:
    """``BehaviorAEngine.execute`` 的返回值（仅决策层，不含 RPA）。"""

    success: bool
    action_type: BehaviorAActionKind
    plan: BehaviorAPlan


class BehaviorAEngine:
    def __init__(
        self,
        cfg: BehaviorAConfig,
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
        higher_priority_pending: bool = False,
        skip_participation_roll: bool = False,
        participation_prob: Optional[float] = None,
        continuation: bool = False,
        rng: random.Random | None = None,
    ) -> BehaviorAPlan:
        """
        生成行为 A 执行计划；不执行 RPA。

        本期仅发弹幕：不生成点赞/关注/分享计划。
        continuation：同房间续发，执行前短延迟（0–3s）；新进房用 first_speak 配置。
        """
        r = rng or random
        if higher_priority_pending:
            return BehaviorAPlan(BehaviorAActionKind.NONE, reason_trace="deferred_higher_priority")
        chk = preconditions_proactive_a(ctx, self.cfg)
        if not chk.ok:
            return BehaviorAPlan(BehaviorAActionKind.NONE, reason_trace=chk.reason)
        if not skip_participation_roll:
            if not roll_participate(
                ctx.room.demand_score,
                participation_cfg=self.participation_cfg,
                participation_prob=participation_prob,
                max_accounts_per_room=self.max_accounts_per_room,
                rng=r,
            ):
                return BehaviorAPlan(BehaviorAActionKind.NONE, reason_trace="participation_roll_miss")

        delay_mode = "continuation" if continuation else "first_enter"
        return self._plan_text_comment(ctx, r, delay_mode=delay_mode)

    def _plan_text_comment(
        self,
        ctx: BehaviorAContext,
        r: random.Random,
        *,
        delay_mode: str = "first_enter",
    ) -> BehaviorAPlan:
        comment = resolve_live_comment(
            LiveCommentRequest(
                scene=LiveCommentScene.BEHAVIOR_A_TEXT,
                room_id=ctx.room.room_id,
                live_id=ctx.room.room_id,
                account_id=ctx.account.account_id,
                demand_score=ctx.room.demand_score,
                room_enter_count=ctx.account.room_enter_count,
            ),
            phrase_book=self.phrase_book,
            rng=r,
        )
        if comment.skip or not comment.text:
            return BehaviorAPlan(BehaviorAActionKind.NONE, reason_trace="phrase_exhausted_or_cooldown")
        if delay_mode == "continuation":
            delay = r.uniform(0, 3)
            trace = f"continuation_live_comment:{comment.tag}"
        else:
            delay = r.uniform(
                self.cfg.randomization.first_speak_after_enter_sec_min,
                self.cfg.randomization.first_speak_after_enter_sec_max,
            )
            trace = f"live_comment:{comment.tag}"
        return BehaviorAPlan(
            BehaviorAActionKind.TEXT_COMMENT,
            text=comment.text,
            delay_before_execute_sec=delay,
            reason_trace=trace,
        )

    def execute(
        self,
        *,
        account: Account,
        room: LiveRoom,
        demand_score: float,
        participation_prob: float,
        rng: random.Random | None = None,
    ) -> BehaviorAExecuteResult:
        """根据账号/直播间与参与概率生成行为计划（不执行 Appium）。"""
        r = rng or random.Random()
        p = max(0.0, min(1.0, participation_prob))
        if p < 1.0 and r.random() >= p:
            plan = BehaviorAPlan(BehaviorAActionKind.NONE, reason_trace="participation_prob_gate")
            return BehaviorAExecuteResult(success=True, action_type=BehaviorAActionKind.NONE, plan=plan)

        ctx = BehaviorAContext(
            room=LiveRoomRuntimeSnapshot(room_id=room.id, demand_score=demand_score),
            account=AccountRuntimeSnapshot(account_id=account.id),
        )
        plan = self.maybe_plan(
            ctx,
            rng=r,
            skip_participation_roll=True,
            participation_prob=p,
        )
        return BehaviorAExecuteResult(success=True, action_type=plan.action, plan=plan)

    def confirm_text_used(self, room_id: str, text: str) -> None:
        self.phrase_book.mark_used(room_id, text)


def sample_speak_interval_sec(cfg: BehaviorAConfig, rng: random.Random | None = None) -> float:
    """两次发言间隔：配置下限 ~ 配置下限×factor_max。"""
    r = rng or random
    lo = cfg.min_interval_between_messages_sec * cfg.randomization.speak_interval_sec_min_factor
    hi = cfg.min_interval_between_messages_sec * cfg.randomization.speak_interval_sec_max_factor
    return r.uniform(lo, hi)
