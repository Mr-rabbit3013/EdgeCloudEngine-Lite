# -*- coding: utf-8 -*-
"""微信 / 视频号 Appium RPA：与 ``tests/android_remote_engine_mount_sample_test.py`` 同构的启动流程 + 导航 + 执行器。"""

from wechat_channel_live.rpa.appium_behavior_executor import AppiumBehaviorAExecutor, execute_behavior_a_plan
from wechat_channel_live.rpa.ui_capture import capture_screen_and_hierarchy
from wechat_channel_live.rpa.appium_bootstrap import (
    bootstrap_appium_for_exit,
    bootstrap_appium_for_wechat,
    dump_and_snapshot,
    ensure_desktop_sdk_on_path,
    exit_live_room,
    load_sdk_env,
    repo_root,
    sdk_root,
    send_live_comment_in_room,
    send_live_comment_text,
    shutdown_appium_session,
)
from wechat_channel_live.rpa.wechat_channels_nav import WeChatChannelsNav
from wechat_channel_live.rpa.wechat_live_ui_config import WeChatLiveUIConfig

__all__ = [
    "AppiumBehaviorAExecutor",
    "WeChatChannelsNav",
    "WeChatLiveUIConfig",
    "capture_screen_and_hierarchy",
    "execute_behavior_a_plan",
    "bootstrap_appium_for_exit",
    "bootstrap_appium_for_wechat",
    "send_live_comment_in_room",
    "send_live_comment_text",
    "exit_live_room",
    "shutdown_appium_session",
    "dump_and_snapshot",
    "ensure_desktop_sdk_on_path",
    "load_sdk_env",
    "repo_root",
    "sdk_root",
]
