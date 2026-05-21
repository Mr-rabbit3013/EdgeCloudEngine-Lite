# -*- coding: utf-8 -*-
"""
轻量冒烟：bootstrap → 导航 → UI 采集 → shutdown。

设备序列号从 ``wechat_channel_live/scheduling_config.json`` 的 ``devices[]`` 读取。

  python -m wechat_channel_live.rpa.wechat_appium_smoke
  python -m wechat_channel_live.rpa.wechat_appium_smoke --device-index 1
"""

from __future__ import annotations

import argparse
import json
import logging
from pathlib import Path

from wechat_channel_live.log_setup import setup_logging

from wechat_channel_live.rpa.appium_bootstrap import (
    bootstrap_appium_for_wechat,
    shutdown_appium_session,
)
from wechat_channel_live.rpa.ui_capture import capture_screen_and_hierarchy
from wechat_channel_live.rpa.wechat_live_ui_config import WeChatLiveUIConfig
from wechat_channel_live.scheduling_config import load_scheduling_config, require_devices
from wechat_channel_live.scheduler_runner import apply_wechat_ui_overrides

logger = logging.getLogger(__name__)


def main() -> None:
    parser = argparse.ArgumentParser(description="微信视频号 Appium 冒烟（读取 scheduling_config.json）")
    parser.add_argument(
        "--device-index",
        type=int,
        default=0,
        help="使用 devices[] 中第几台设备（0 起）",
    )
    args = parser.parse_args()

    cfg = load_scheduling_config()
    devices = require_devices(cfg)
    if args.device_index < 0 or args.device_index >= len(devices):
        raise IndexError(f"device-index={args.device_index} 超出 devices 范围 (0..{len(devices) - 1})")

    device = devices[args.device_index]
    ui = apply_wechat_ui_overrides(
        WeChatLiveUIConfig(),
        {**cfg.wechat_ui, **device.wechat_ui},
    )

    logger.info("冒烟设备: %s account_ids=%s", device.device_id, device.account_ids)
    bootstrap_appium_for_wechat(ui, device=device.device_id)
    try:
        repo = Path(__file__).resolve().parents[2]
        out_dir = repo / "tests" / "wechat_channel_live_smoke" / device.device_id
        out_dir.mkdir(parents=True, exist_ok=True)
        meta = capture_screen_and_hierarchy(
            out_dir,
            prefix="wechat_channel_live_smoke",
            device_id=device.device_id,
        )
        report = {"ok": True, "device_id": device.device_id, "artifacts": meta}
        (out_dir / "wechat_channel_live_smoke_report.json").write_text(
            json.dumps(report, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
    finally:
        shutdown_appium_session()


if __name__ == "__main__":
    setup_logging()
    try:
        main()
    except Exception as e:
        logger.exception("wechat_appium_smoke failed: %s", e)
        raise
