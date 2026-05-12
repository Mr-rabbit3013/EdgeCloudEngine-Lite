# -*- coding: utf-8 -*-
"""
打开微信并尝试进入「视频号 → 直播」流程。

与 ``tests/android_remote_engine_mount_sample_test.py`` 一致：
先由 ``appium_bootstrap.bootstrap_appium_for_wechat()`` 完成环境与会话；
本模块仅使用 ``auto_engine_client.api.appium.automator`` 的 ``start_app`` / ``touch_by_selector`` / ``wait`` 等顶层 API。
"""

from __future__ import annotations

import logging
import time
from typing import Optional

from wechat_channel_live.rpa.appium_bootstrap import ensure_desktop_sdk_on_path
from wechat_channel_live.rpa.wechat_live_ui_config import WeChatLiveUIConfig

logger = logging.getLogger(__name__)


class WeChatChannelsNav:
    def __init__(self, ui: Optional[WeChatLiveUIConfig] = None):
        self.ui = ui or WeChatLiveUIConfig()

    def launch_wechat_main(self, settle_sec: float = 2.0) -> bool:
        """拉起微信至主界面（与样例 ``start_app(APP_PKG, APP_ACTIVITY)`` 相同）。"""
        ensure_desktop_sdk_on_path()
        from auto_engine_client.api.appium.automator import start_app

        try:
            start_app(self.ui.wechat_package, self.ui.main_launcher_activity)
            time.sleep(settle_sec)
            return True
        except Exception as e:
            logger.exception("launch_wechat_main failed: %s", e)
            return False

    def open_video_channel_from_discover(self, timeout: float = 12.0) -> bool:
        """底部「发现」→「视频号」：``wait`` + ``touch_by_selector``（与样例一致）。"""
        ensure_desktop_sdk_on_path()
        from auto_engine_client.api.by import By
        from auto_engine_client.api.appium.automator import touch_by_selector, wait

        try:
            if wait(By.text(self.ui.tab_discover_text), timeout=timeout):
                touch_by_selector(By.text(self.ui.tab_discover_text))
                time.sleep(0.8)
            else:
                logger.warning("tab 未发现: %s", self.ui.tab_discover_text)
                return False
            if not wait(By.text(self.ui.video_channel_entry_text), timeout=timeout):
                logger.warning("未找到视频号入口: %s", self.ui.video_channel_entry_text)
                return False
            touch_by_selector(By.text(self.ui.video_channel_entry_text))
            time.sleep(1.2)
            return True
        except Exception as e:
            logger.exception("open_video_channel_from_discover failed: %s", e)
            return False

    def try_open_channels_via_deep_link(self, settle_sec: float = 2.0) -> bool:
        if not self.ui.channels_deep_link:
            return False
        ensure_desktop_sdk_on_path()
        from auto_engine_client.api.appium.automator import open_url

        try:
            open_url(self.ui.channels_deep_link)
            time.sleep(settle_sec)
            return True
        except Exception as e:
            logger.warning("deep link open failed: %s", e)
            return False

    def enter_live_list_and_open_card(self, timeout: float = 15.0) -> bool:
        hint = self.ui.live_room_card_text_hint
        if not hint:
            logger.info("live_room_card_text_hint 未配置，跳过 enter_live_list_and_open_card")
            return False
        ensure_desktop_sdk_on_path()
        from auto_engine_client.api.by import By
        from auto_engine_client.api.appium.automator import touch_by_selector, wait

        try:
            if self.ui.inner_live_tab_text:
                if wait(By.text(self.ui.inner_live_tab_text), timeout=timeout):
                    touch_by_selector(By.text(self.ui.inner_live_tab_text))
                    time.sleep(1.0)
            if not wait(By.text_contains(hint), timeout=timeout):
                logger.warning("未找到直播间卡片文案: %s", hint)
                return False
            touch_by_selector(By.text_contains(hint))
            time.sleep(2.0)
            return True
        except Exception as e:
            logger.exception("enter_live_list_and_open_card failed: %s", e)
            return False

    def goto_channels_live_default_path(self) -> bool:
        if self.try_open_channels_via_deep_link():
            return True
        if not self.launch_wechat_main():
            return False
        if not self.open_video_channel_from_discover():
            return False
        self.enter_live_list_and_open_card()
        return True
