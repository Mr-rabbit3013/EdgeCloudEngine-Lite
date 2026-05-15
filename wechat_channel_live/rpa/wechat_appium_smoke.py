# -*- coding: utf-8 -*-
"""
轻量冒烟：与 ``example_usage`` 同源 RPA 链，仅 bootstrap → 导航 → UI 采集 → shutdown。

  python -m wechat_channel_live.rpa.wechat_appium_smoke

完整演示请优先使用 ``python -m wechat_channel_live.example_usage``。
"""

from __future__ import annotations

import json
import logging
from pathlib import Path

from wechat_channel_live.rpa.appium_bootstrap import (
    bootstrap_appium_for_wechat,
    shutdown_appium_session,
)
from wechat_channel_live.rpa.ui_capture import capture_screen_and_hierarchy
from wechat_channel_live.rpa.wechat_channels_nav import WeChatChannelsNav
from wechat_channel_live.rpa.wechat_live_ui_config import WeChatLiveUIConfig

logger = logging.getLogger(__name__)


def main() -> None:
    ui = WeChatLiveUIConfig()
    bootstrap_appium_for_wechat(ui)
    try:
        from auto_engine_client.api.appium.automator import engine_appium

        nav = WeChatChannelsNav(ui, engine_appium.driver)
        nav.goto_channels_live_default_path()
        repo = Path(__file__).resolve().parents[2]
        out_dir = repo / "tests" / "wechat_channel_live_smoke"
        out_dir.mkdir(parents=True, exist_ok=True)
        meta = capture_screen_and_hierarchy(out_dir, prefix="wechat_channel_live_smoke")
        report = {"ok": True, "artifacts": meta}
        (out_dir / "wechat_channel_live_smoke_report.json").write_text(
            json.dumps(report, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
    finally:
        shutdown_appium_session()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    try:
        main()
    except Exception as e:
        logger.exception("wechat_appium_smoke failed: %s", e)
        raise
