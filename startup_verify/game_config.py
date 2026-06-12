from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional

_MODULE_DIR = Path(__file__).resolve().parent
DEFAULT_GAME_CONFIG_PATH = _MODULE_DIR / "game_config.json"


@dataclass
class GameVerifyConfig:
    game_name: str
    expected_player_count: int
    room_check_interval_sec: float = 5.0
    room_check_timeout_sec: float = 120.0
    room_enter_wait_sec: float = 8.0
    success_keywords: List[str] = field(default_factory=list)
    in_game_success_keywords: List[str] = field(default_factory=list)
    in_game_keyword_groups: List[List[str]] = field(default_factory=list)
    ready_player_keyword: str = "准备"
    player_name_markers: List[str] = field(default_factory=lambda: ["玩家"])
    player_count_regexes: List[str] = field(default_factory=list)


def _resolve_game_config_path(path: Optional[str] = None) -> Path:
    if path:
        return Path(path).expanduser().resolve()
    return DEFAULT_GAME_CONFIG_PATH


def load_game_verify_config(game_name: str, path: Optional[str] = None) -> GameVerifyConfig:
    cfg_path = _resolve_game_config_path(path)
    raw = json.loads(cfg_path.read_text(encoding="utf-8"))
    games = raw.get("games") or {}
    item = games.get(game_name)
    if not isinstance(item, dict):
        raise ValueError(f"game_config.json 中未找到游戏配置: {game_name}")

    regexes = [str(x) for x in (item.get("player_count_regexes") or []) if str(x).strip()]
    if not regexes:
        expected = int(item.get("expected_player_count", 4))
        regexes = [rf"(\d)\s*/\s*{expected}", rf"(\d)\s*人"]

    return GameVerifyConfig(
        game_name=game_name,
        expected_player_count=int(item.get("expected_player_count", 4)),
        room_check_interval_sec=float(item.get("room_check_interval_sec", 5.0)),
        room_check_timeout_sec=float(item.get("room_check_timeout_sec", 120.0)),
        room_enter_wait_sec=float(item.get("room_enter_wait_sec", 8.0)),
        success_keywords=[str(x).strip() for x in (item.get("success_keywords") or []) if str(x).strip()],
        in_game_success_keywords=[
            str(x).strip() for x in (item.get("in_game_success_keywords") or []) if str(x).strip()
        ],
        in_game_keyword_groups=[
            [str(k).strip() for k in group if str(k).strip()]
            for group in (item.get("in_game_keyword_groups") or [])
            if isinstance(group, list) and group
        ],
        ready_player_keyword=str(item.get("ready_player_keyword", "准备")).strip() or "准备",
        player_name_markers=[
            str(x).strip() for x in (item.get("player_name_markers") or ["玩家"]) if str(x).strip()
        ],
        player_count_regexes=regexes,
    )


def compile_player_count_patterns(cfg: GameVerifyConfig) -> List[re.Pattern]:
    patterns: List[re.Pattern] = []
    for pattern in cfg.player_count_regexes:
        try:
            patterns.append(re.compile(pattern))
        except re.error:
            continue
    expected = cfg.expected_player_count
    patterns.append(re.compile(rf"(\d)\s*/\s*{expected}"))
    patterns.append(re.compile(rf"^{expected}\s*人$"))
    return patterns
