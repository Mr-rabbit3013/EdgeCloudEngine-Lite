# -*- coding: utf-8 -*-
"""wechat_channel_live 统一日志配置。"""

from __future__ import annotations

import logging
import sys
from typing import Optional

_CONFIGURED = False

DEFAULT_FORMAT = "%(asctime)s %(levelname)s | %(message)s"
DEFAULT_DATEFMT = "%H:%M:%S"


def setup_logging(level: int = logging.INFO, *, force: bool = False) -> None:
    """配置根 logger：仅输出到 stderr，避免与 print 重复。"""
    global _CONFIGURED
    root = logging.getLogger()
    if _CONFIGURED and not force:
        return

    root.handlers.clear()
    handler = logging.StreamHandler(sys.stderr)
    handler.setFormatter(logging.Formatter(fmt=DEFAULT_FORMAT, datefmt=DEFAULT_DATEFMT))
    root.addHandler(handler)
    root.setLevel(level)

    for name in ("urllib3", "selenium", "appium"):
        logging.getLogger(name).setLevel(logging.WARNING)

    # DesktopClientSdk 的 engineLog 自带 Handler；禁止向 root 传播，避免每条 SDK 日志出现两次
    for name in ("engineLog",):
        sdk_logger = logging.getLogger(name)
        sdk_logger.propagate = False

    _CONFIGURED = True


def get_logger(name: Optional[str] = None) -> logging.Logger:
    """获取模块 logger；若尚未配置则使用默认 setup。"""
    if not _CONFIGURED:
        setup_logging()
    return logging.getLogger(name)
