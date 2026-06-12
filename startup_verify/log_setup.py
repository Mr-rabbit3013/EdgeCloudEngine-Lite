from __future__ import annotations

import logging
import os
import sys
from datetime import date
from pathlib import Path
from typing import Optional, Union

_REPO_ROOT = Path(__file__).resolve().parents[1]
_DEFAULT_LOG_SUBDIR = _REPO_ROOT / "logs" / "startup_verify"
_CONFIGURED = False
_ACTIVE_LOG_DIR: Optional[Path] = None

CONSOLE_FORMAT = "%(asctime)s %(levelname)s | %(message)s"
CONSOLE_DATEFMT = "%H:%M:%S"
FILE_FORMAT = "%(asctime)s %(levelname)s | %(name)s | %(message)s"
FILE_DATEFMT = "%Y-%m-%d %H:%M:%S"


def resolve_log_dir(explicit: Optional[Union[str, Path]] = None) -> Path:
    if explicit is not None:
        return Path(explicit).expanduser().resolve()
    env = os.environ.get("STARTUP_VERIFY_LOG_DIR", "").strip()
    if env:
        return Path(env).expanduser().resolve()
    return _DEFAULT_LOG_SUBDIR


def current_daily_log_path(log_dir: Optional[Path] = None) -> Path:
    base = log_dir or _ACTIVE_LOG_DIR or resolve_log_dir()
    return base / f"startup_verify_{date.today():%Y-%m-%d}.log"


class DailyFileHandler(logging.Handler):
    def __init__(self, log_dir: Path) -> None:
        super().__init__()
        self.log_dir = log_dir
        self.log_dir.mkdir(parents=True, exist_ok=True)
        self._current_day = date.today()
        self._path = current_daily_log_path(self.log_dir)
        self._stream = open(self._path, "a", encoding="utf-8")

    def emit(self, record: logging.LogRecord) -> None:
        today = date.today()
        if today != self._current_day:
            self._stream.close()
            self._current_day = today
            self._path = current_daily_log_path(self.log_dir)
            self._stream = open(self._path, "a", encoding="utf-8")
        msg = self.format(record)
        self._stream.write(msg + "\n")
        self._stream.flush()

    def close(self) -> None:
        try:
            self._stream.close()
        finally:
            super().close()


def setup_logging(level: int = logging.INFO, log_dir: Optional[Union[str, Path]] = None) -> Path:
    global _CONFIGURED, _ACTIVE_LOG_DIR
    resolved = resolve_log_dir(log_dir)
    resolved.mkdir(parents=True, exist_ok=True)
    _ACTIVE_LOG_DIR = resolved

    root = logging.getLogger()
    root.setLevel(level)
    if _CONFIGURED:
        return resolved

    console = logging.StreamHandler(sys.stdout)
    console.setLevel(level)
    console.setFormatter(logging.Formatter(CONSOLE_FORMAT, CONSOLE_DATEFMT))

    file_handler = DailyFileHandler(resolved)
    file_handler.setLevel(level)
    file_handler.setFormatter(logging.Formatter(FILE_FORMAT, FILE_DATEFMT))

    root.addHandler(console)
    root.addHandler(file_handler)
    _CONFIGURED = True
    return resolved


def get_logger(name: str) -> logging.Logger:
    return logging.getLogger(name)
