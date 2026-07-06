from __future__ import annotations

import configparser
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple


@dataclass
class RequestRoomConfig:
    room_id: int
    enable: int = 1
    robot_type: int = 2
    time_out: int = 2000
    time_out_long_need_robot: int = 10000
    raw: Dict[str, str] = field(default_factory=dict)


@dataclass
class MirrorRoomLink:
    passive_room_id: int
    request_room_id: int


@dataclass
class MirrorRobotConfig:
    request_rooms: Dict[int, RequestRoomConfig] = field(default_factory=dict)
    mirror_links: List[MirrorRoomLink] = field(default_factory=list)
    mirror_priority: Dict[int, int] = field(default_factory=dict)
    passive_conditions: Dict[int, Dict[str, str]] = field(default_factory=dict)
    raw_sections: Dict[str, Dict[str, str]] = field(default_factory=dict)

    @property
    def passive_room_ids(self) -> Set[int]:
        return {link.passive_room_id for link in self.mirror_links}

    @property
    def request_room_ids(self) -> Set[int]:
        return set(self.request_rooms.keys())

    def links_to(self, request_room_id: int) -> List[MirrorRoomLink]:
        return [x for x in self.mirror_links if x.request_room_id == request_room_id]

    def top_priority_request_room(self) -> Optional[int]:
        if not self.mirror_priority:
            return max(self.request_room_ids) if self.request_room_ids else None
        return max(self.mirror_priority.items(), key=lambda kv: kv[1])[0]


_SECTION_REQUEST = re.compile(r"^RequestRoom_(\d+)$", re.I)
_SECTION_MIRROR = re.compile(r"^MirrorRoom_(\d+)<(\d+)>$", re.I)


def _parse_int(value: str, default: int = 0) -> int:
    try:
        return int(str(value).strip())
    except (TypeError, ValueError):
        return default


def parse_mirror_robot_config(text: str) -> MirrorRobotConfig:
    parser = configparser.ConfigParser()
    parser.optionxform = str
    parser.read_string(text)

    cfg = MirrorRobotConfig()
    for section in parser.sections():
        items = dict(parser.items(section))
        cfg.raw_sections[section] = items

        m_req = _SECTION_REQUEST.match(section)
        if m_req:
            room_id = int(m_req.group(1))
            cfg.request_rooms[room_id] = RequestRoomConfig(
                room_id=room_id,
                enable=_parse_int(items.get("Enable", "1"), 1),
                robot_type=_parse_int(items.get("RobotType", "2"), 2),
                time_out=_parse_int(items.get("TimeOut", "2000"), 2000),
                time_out_long_need_robot=_parse_int(items.get("TimeOutLongNeedRobot", "10000"), 10000),
                raw=items,
            )
            continue

        m_mirror = _SECTION_MIRROR.match(section)
        if m_mirror:
            passive = int(m_mirror.group(1))
            request = int(m_mirror.group(2))
            cfg.mirror_links.append(MirrorRoomLink(passive_room_id=passive, request_room_id=request))
            cfg.passive_conditions[passive] = items
            continue

        if section.lower() == "mirrorpriority":
            for key, val in items.items():
                if key.isdigit():
                    cfg.mirror_priority[int(key)] = _parse_int(val, 0)
    return cfg


def load_mirror_robot_config(path: Path) -> MirrorRobotConfig:
    return parse_mirror_robot_config(path.read_text(encoding="utf-8", errors="replace"))


def default_config_path(game_abbr: str, base_share: str = r"\\192.168.105.41\game") -> Path:
    return Path(base_share) / game_abbr / "server_room" / "MirrorRobotConfig.ini"


def load_game_mirror_config(game_abbr: str, *, base_share: str = r"\\192.168.105.41\game") -> MirrorRobotConfig:
    path = default_config_path(game_abbr, base_share)
    if not path.is_file():
        raise FileNotFoundError(f"MirrorRobotConfig 不存在: {path}")
    return load_mirror_robot_config(path)


def config_to_ini_text(cfg: MirrorRobotConfig, overrides: Optional[Dict[str, Dict[str, str]]] = None) -> str:
    """将解析后的配置写回 ini 文本（用于测试模板覆盖）。"""
    lines: List[str] = []
    overrides = overrides or {}

    for section, items in cfg.raw_sections.items():
        merged = dict(items)
        if section in overrides:
            merged.update({k: str(v) for k, v in overrides[section].items()})
        lines.append(f"[{section}]")
        for k, v in merged.items():
            lines.append(f"{k}={v}")
        lines.append("")
    return "\n".join(lines).strip() + "\n"
