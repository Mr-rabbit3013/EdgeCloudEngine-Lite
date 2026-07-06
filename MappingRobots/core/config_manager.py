from __future__ import annotations

import json
import shutil
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Optional

from MappingRobots.core.mirror_config import (
    MirrorRobotConfig,
    config_to_ini_text,
    default_config_path,
    load_game_mirror_config,
    load_mirror_robot_config,
    parse_mirror_robot_config,
)

_PACKAGE_DIR = Path(__file__).resolve().parents[1]
TEMPLATE_DIR = _PACKAGE_DIR / "config" / "templates"


class ConfigManager:
    def __init__(
        self,
        game_abbr: str,
        *,
        base_share: str = r"\\192.168.105.41\game",
        backup_dir: Optional[Path] = None,
    ) -> None:
        self.game_abbr = game_abbr
        self.base_share = base_share
        self.config_path = default_config_path(game_abbr, base_share)
        self.backup_dir = backup_dir or (_PACKAGE_DIR / "runtime" / "ini_backups" / game_abbr)
        self.backup_dir.mkdir(parents=True, exist_ok=True)
        self._backup_path: Optional[Path] = None
        self._baseline: Optional[MirrorRobotConfig] = None

    def load_baseline(self) -> MirrorRobotConfig:
        if self._baseline is None:
            if self.config_path.is_file():
                self._baseline = load_mirror_robot_config(self.config_path)
            else:
                sample = TEMPLATE_DIR / f"{self.game_abbr}_MirrorRobotConfig.sample.ini"
                if sample.is_file():
                    self._baseline = load_mirror_robot_config(sample)
                else:
                    self._baseline = parse_mirror_robot_config("")
        return self._baseline

    def backup(self) -> Path:
        if not self.config_path.is_file():
            raise FileNotFoundError(f"无法备份，配置不存在: {self.config_path}")
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        dest = self.backup_dir / f"MirrorRobotConfig_{stamp}.ini.bak"
        shutil.copy2(self.config_path, dest)
        self._backup_path = dest
        return dest

    def apply(
        self,
        *,
        ini_template: str = "",
        ini_override: Optional[Dict[str, Dict[str, str]]] = None,
        dry_run: bool = False,
    ) -> str:
        baseline = self.load_baseline()
        overrides: Dict[str, Dict[str, str]] = {}

        if ini_template:
            tpl_path = TEMPLATE_DIR / ini_template
            if not tpl_path.suffix:
                tpl_path = TEMPLATE_DIR / f"{ini_template}.ini"
            if tpl_path.is_file():
                baseline = load_mirror_robot_config(tpl_path)

        if ini_override:
            for section, kv in ini_override.items():
                merged = dict(overrides.get(section, {}))
                merged.update({k: str(v) for k, v in kv.items()})
                overrides[section] = merged

        text = config_to_ini_text(baseline, overrides)
        if dry_run:
            return text
        if not self.config_path.parent.exists():
            raise FileNotFoundError(f"配置目录不存在: {self.config_path.parent}")
        if self.config_path.is_file() and not self._backup_path:
            self.backup()
        self.config_path.write_text(text, encoding="utf-8")
        return text

    def restore(self) -> None:
        if self._backup_path and self._backup_path.is_file():
            shutil.copy2(self._backup_path, self.config_path)
