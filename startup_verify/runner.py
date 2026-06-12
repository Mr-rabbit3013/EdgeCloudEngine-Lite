from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any, Dict

from startup_verify.server.orchestrator import run_verify_cycle
from startup_verify.verify_config import CONFIG_FILE_PATH, load_verify_config

logger = logging.getLogger(__name__)


def run_logic_only(config_path: Path) -> Dict[str, Any]:
    cfg = load_verify_config(str(config_path))
    return run_verify_cycle(cfg, execute=False, config_path=config_path, connect_adb=False)


def run_execute_plan(config_path: Path, *, connect_adb: bool = True) -> Dict[str, Any]:
    cfg = load_verify_config(str(config_path))
    if not cfg.app.package or not cfg.app.activity:
        raise ValueError("verify_config.json 中 app.package / app.activity 未配置")
    return run_verify_cycle(cfg, execute=True, config_path=config_path, connect_adb=connect_adb)
