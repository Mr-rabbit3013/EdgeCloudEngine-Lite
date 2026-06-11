# -*- coding: utf-8 -*-
"""
``BehaviorAExecutor`` 的 Appium 实现。

与 ``tests/android_remote_engine_mount_sample_test.py`` 一致：使用
``touch_by_selector`` / ``wait`` / ``text`` 等 ``automator`` 顶层函数。
会话须先通过 ``appium_bootstrap.bootstrap_appium_for_wechat()`` 建立。
"""

from __future__ import annotations

import logging
import time
from typing import Optional

from wechat_channel_live.interfaces import BehaviorAExecutor
from wechat_channel_live.rpa.appium_bootstrap import ensure_desktop_sdk_on_path
from wechat_channel_live.rpa.wechat_channels_nav import WeChatChannelsNav
from wechat_channel_live.rpa.wechat_live_ui_config import WeChatLiveUIConfig

logger = logging.getLogger(__name__)


class AppiumBehaviorAExecutor:
    def __init__(
        self,
        ui: Optional[WeChatLiveUIConfig] = None,
        nav: Optional[WeChatChannelsNav] = None,
        finder_timeout: float = 8.0,
    ):
        self.ui = ui or WeChatLiveUIConfig()
        self.nav = nav or WeChatChannelsNav(self.ui)
        self.finder_timeout = finder_timeout

    def like_live(self, room_id: str, account_id: str) -> bool:
        ensure_desktop_sdk_on_path()
        from auto_engine_client.api.by import By
        from auto_engine_client.api.appium.automator import touch_by_selector, wait

        hint = self.ui.live_like_text_or_desc
        if not hint:
            logger.warning("[%s/%s] like_live: 未配置 live_like_text_or_desc", room_id, account_id)
            return False
        try:
            sel = By.text_contains(hint) if len(hint) > 6 else By.text(hint)
            if not wait(sel, timeout=self.finder_timeout):
                return False
            touch_by_selector(sel, times=2)
            time.sleep(0.3)
            return True
        except Exception as e:
            logger.exception("like_live: %s", e)
            return False

    def follow_anchor(self, room_id: str, account_id: str) -> bool:
        ensure_desktop_sdk_on_path()
        from auto_engine_client.api.by import By
        from auto_engine_client.api.appium.automator import touch_by_selector, wait

        label = self.ui.live_follow_text or "关注"
        try:
            sel = By.text(label)
            if not wait(sel, timeout=self.finder_timeout):
                return False
            touch_by_selector(sel)
            time.sleep(0.5)
            return True
        except Exception as e:
            logger.exception("follow_anchor: %s", e)
            return False

    def share_to_friend(self, room_id: str, account_id: str) -> bool:
        ensure_desktop_sdk_on_path()
        from auto_engine_client.api.by import By
        from auto_engine_client.api.appium.automator import touch_by_selector, wait

        if not self.ui.share_panel_entry_desc and not self.ui.share_target_friend_name:
            logger.warning("[%s/%s] share_to_friend: 未配置分享链路", room_id, account_id)
            return False
        try:
            if self.ui.share_panel_entry_desc:
                sel = By.desc_contains(self.ui.share_panel_entry_desc)
                if wait(sel, timeout=self.finder_timeout):
                    touch_by_selector(sel)
                    time.sleep(0.8)
            if self.ui.share_target_friend_name:
                sel2 = By.text_contains(self.ui.share_target_friend_name)
                if wait(sel2, timeout=self.finder_timeout):
                    touch_by_selector(sel2)
                    time.sleep(0.5)
                    return True
            return False
        except Exception as e:
            logger.exception("share_to_friend: %s", e)
            return False

    def send_comment(self, room_id: str, account_id: str, text: str) -> bool:
        ensure_desktop_sdk_on_path()
        from auto_engine_client.api.by import By
        from auto_engine_client.api.appium.automator import text as send_text
        from auto_engine_client.api.appium.automator import touch_by_selector, wait

        hint = self.ui.live_comment_edit_hint
        if not hint:
            logger.warning("[%s/%s] send_comment: 未配置 live_comment_edit_hint", room_id, account_id)
            return False
        try:
            if hint.startswith("desc:"):
                box = By.desc_contains(hint.replace("desc:", "", 1))
            elif hint.startswith("text:"):
                box = By.text_contains(hint.replace("text:", "", 1))
            else:
                box = By.text_contains(hint)
            if not wait(box, timeout=self.finder_timeout):
                return False
            if not send_text(box, text, timeout=self.finder_timeout):
                return False
            send_label = self.ui.live_send_button_text or "发送"
            send_sel = By.text(send_label)
            if wait(send_sel, timeout=self.finder_timeout):
                touch_by_selector(send_sel)
            time.sleep(0.4)
            return True
        except Exception as e:
            logger.exception("send_comment: %s", e)
            return False


def execute_behavior_a_plan(
    executor: BehaviorAExecutor,
    plan,
    room_id: str,
    account_id: str,
    delay: bool = True,
    behavior_kind: str = "behavior_a",
) -> bool:
    from wechat_channel_live.behavior_a import BehaviorAActionKind, BehaviorAPlan

    if not isinstance(plan, BehaviorAPlan):
        raise TypeError("plan must be BehaviorAPlan")
    if delay and plan.delay_before_execute_sec > 0:
        time.sleep(plan.delay_before_execute_sec)
    if plan.action == BehaviorAActionKind.NONE:
        return True
    if plan.action == BehaviorAActionKind.LIKE:
        return executor.like_live(room_id, account_id)
    if plan.action == BehaviorAActionKind.FOLLOW:
        return executor.follow_anchor(room_id, account_id)
    if plan.action == BehaviorAActionKind.SHARE:
        return executor.share_to_friend(room_id, account_id)
    if plan.action == BehaviorAActionKind.TEXT_COMMENT:
        if not plan.text:
            return False
        ok = executor.send_comment(room_id, account_id, plan.text)
        if ok:
            from wechat_channel_live.timeline_daily import note_sent

            note_sent(text=plan.text, behavior_kind=behavior_kind)
        return ok
    return False
