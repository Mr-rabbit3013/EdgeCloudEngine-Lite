# -*- coding: utf-8 -*-
"""wechat_channel_live 统一日志配置：控制台 + 按天滚动本地文件。"""

from __future__ import annotations

import logging
import os
import sys
from datetime import date
from pathlib import Path
from typing import Optional, Union

_REPO_ROOT = Path(__file__).resolve().parents[1]
_DEFAULT_LOG_SUBDIR = Path("logs") / "wechat_channel_live"

_CONFIGURED = False
_ACTIVE_LOG_DIR: Optional[Path] = None

CONSOLE_FORMAT = "%(asctime)s %(levelname)s | %(message)s"
CONSOLE_DATEFMT = "%H:%M:%S"
FILE_FORMAT = "%(asctime)s %(levelname)s | %(name)s | %(message)s"
FILE_DATEFMT = "%Y-%m-%d %H:%M:%S"


def resolve_log_dir(log_dir: Optional[Union[str, Path]] = None) -> Path:
    """
    日志目录优先级：参数 > 环境变量 ``WECHAT_CHANNEL_LIVE_LOG_DIR`` > 仓库 ``logs/wechat_channel_live``。
    """
    if log_dir is not None and str(log_dir).strip():
        return Path(log_dir).expanduser().resolve()
    env = (os.environ.get("WECHAT_CHANNEL_LIVE_LOG_DIR") or "").strip()
    if env:
        return Path(env).expanduser().resolve()
    return (_REPO_ROOT / _DEFAULT_LOG_SUBDIR).resolve()


def current_daily_log_path(log_dir: Optional[Union[str, Path]] = None) -> Path:
    """当日日志文件路径。"""
    return resolve_log_dir(log_dir) / f"wechat_channel_live_{date.today().isoformat()}.log"


class DailyFileHandler(logging.Handler):
    """按自然日切换本地日志文件：``wechat_channel_live_YYYY-MM-DD.log``。"""

    def __init__(self, log_dir: Path) -> None:
        super().__init__()
        self.log_dir = log_dir
        self.log_dir.mkdir(parents=True, exist_ok=True)
        self._current_date: Optional[str] = None
        self._stream_handler: Optional[logging.FileHandler] = None

    def _ensure_handler(self) -> logging.FileHandler:
        today = date.today().isoformat()
        if self._stream_handler is not None and self._current_date == today:
            return self._stream_handler
        if self._stream_handler is not None:
            self._stream_handler.close()
        path = self.log_dir / f"wechat_channel_live_{today}.log"
        handler = logging.FileHandler(path, encoding="utf-8", mode="a")
        if self.formatter is not None:
            handler.setFormatter(self.formatter)
        self._stream_handler = handler
        self._current_date = today
        return handler

    def emit(self, record: logging.LogRecord) -> None:
        try:
            self._ensure_handler().emit(record)
        except Exception:
            self.handleError(record)

    def close(self) -> None:
        if self._stream_handler is not None:
            self._stream_handler.close()
            self._stream_handler = None
        super().close()


def setup_logging(
    level: int = logging.INFO,
    *,
    force: bool = False,
    log_dir: Optional[Union[str, Path]] = None,
    file_logging: bool = True,
) -> Optional[Path]:
    """
    配置根 logger：stderr 控制台 + 按天本地文件。

    本地目录默认：``<仓库>/logs/wechat_channel_live/wechat_channel_live_YYYY-MM-DD.log``。

    返回当日日志文件路径（未启用文件日志时返回 None）。
    """
    global _CONFIGURED, _ACTIVE_LOG_DIR
    root = logging.getLogger()
    if _CONFIGURED and not force:
        return current_daily_log_path(_ACTIVE_LOG_DIR) if file_logging and _ACTIVE_LOG_DIR else None

    root.handlers.clear()

    console = logging.StreamHandler(sys.stderr)
    console.setFormatter(logging.Formatter(fmt=CONSOLE_FORMAT, datefmt=CONSOLE_DATEFMT))
    root.addHandler(console)

    daily_path: Optional[Path] = None
    if file_logging:
        _ACTIVE_LOG_DIR = resolve_log_dir(log_dir)
        file_handler = DailyFileHandler(_ACTIVE_LOG_DIR)
        file_handler.setFormatter(logging.Formatter(fmt=FILE_FORMAT, datefmt=FILE_DATEFMT))
        root.addHandler(file_handler)
        daily_path = current_daily_log_path(_ACTIVE_LOG_DIR)

    root.setLevel(level)

    for name in ("urllib3", "selenium", "appium"):
        logging.getLogger(name).setLevel(logging.WARNING)

    # DesktopClientSdk 的 engineLog 自带 Handler；禁止向 root 传播，避免每条 SDK 日志出现两次
    for name in ("engineLog",):
        sdk_logger = logging.getLogger(name)
        sdk_logger.propagate = False

    _CONFIGURED = True

    if daily_path is not None:
        logging.getLogger(__name__).info(
            "[日志] 本地按天文件已启用 path=%s（可用环境变量 WECHAT_CHANNEL_LIVE_LOG_DIR 改目录）",
            daily_path,
        )

    return daily_path


def get_logger(name: Optional[str] = None) -> logging.Logger:
    """获取模块 logger；若尚未配置则使用默认 setup。"""
    if not _CONFIGURED:
        setup_logging()
    return logging.getLogger(name)
