from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from MappingRobots.core.areainfo_client import fetch_areainfo, fix_mojibake_text, AreainfoSettings
from MappingRobots.core.models import GameProfile, OcrClickTarget


@dataclass
class RoomNav:
    room_id: int
    room_name: str
    hall_id: str
    hall_name: str
    area_type: int = -1


@dataclass
class AreaCatalog:
    """areainfo 解析结果：先 hall（区）再 room（房）。"""

    appcode: str
    halls: Dict[str, str] = field(default_factory=dict)
    rooms: Dict[int, RoomNav] = field(default_factory=dict)

    @classmethod
    def from_areainfo(cls, appcode: str, data: Dict[str, Any]) -> "AreaCatalog":
        halls: Dict[str, str] = {}
        rooms: Dict[int, RoomNav] = {}
        for hall_id, hall in data.items():
            if not isinstance(hall, dict):
                continue
            hall_key = str(hall_id)
            hall_name = fix_mojibake_text(str(hall.get("name", "")).strip())
            if hall_name:
                halls[hall_key] = hall_name
            area_type = int(hall.get("type", -1) if hall.get("type") is not None else -1)
            for rid, room in (hall.get("room") or {}).items():
                if not isinstance(room, dict):
                    continue
                try:
                    room_id = int(rid)
                except (TypeError, ValueError):
                    continue
                room_name = fix_mojibake_text(str(room.get("name", "")).strip())
                rooms[room_id] = RoomNav(
                    room_id=room_id,
                    room_name=room_name,
                    hall_id=hall_key,
                    hall_name=hall_name,
                    area_type=area_type,
                )
        return cls(appcode=appcode, halls=halls, rooms=rooms)

    @classmethod
    def load(cls, *, appcode: str, settings: Optional[AreainfoSettings] = None) -> "AreaCatalog":
        data = fetch_areainfo(appcode=appcode, settings=settings)
        return cls.from_areainfo(appcode, data)

    def hall_target_for_room(self, room_id: int) -> Optional[OcrClickTarget]:
        nav = self.rooms.get(int(room_id))
        if not nav or not nav.hall_name:
            return None
        return OcrClickTarget(text=nav.hall_name)

    def room_target_for_room(self, room_id: int) -> Optional[OcrClickTarget]:
        nav = self.rooms.get(int(room_id))
        if not nav or not nav.room_name:
            return None
        return OcrClickTarget(text=nav.room_name)

    def room_display_name(self, room_id: int) -> str:
        nav = self.rooms.get(int(room_id))
        return nav.room_name if nav else str(room_id)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "appcode": self.appcode,
            "halls": dict(self.halls),
            "rooms": {
                str(rid): {
                    "room_id": nav.room_id,
                    "room_name": nav.room_name,
                    "hall_id": nav.hall_id,
                    "hall_name": nav.hall_name,
                    "area_type": nav.area_type,
                }
                for rid, nav in self.rooms.items()
            },
        }

    @classmethod
    def from_dict(cls, raw: Dict[str, Any]) -> "AreaCatalog":
        rooms: Dict[int, RoomNav] = {}
        for rid, item in (raw.get("rooms") or {}).items():
            if not isinstance(item, dict):
                continue
            rooms[int(rid)] = RoomNav(
                room_id=int(item.get("room_id", rid)),
                room_name=str(item.get("room_name", "")),
                hall_id=str(item.get("hall_id", "")),
                hall_name=str(item.get("hall_name", "")),
                area_type=int(item.get("area_type", -1)),
            )
        return cls(
            appcode=str(raw.get("appcode", "")),
            halls={str(k): str(v) for k, v in (raw.get("halls") or {}).items()},
            rooms=rooms,
        )


def apply_area_catalog_to_game(game: GameProfile, catalog: AreaCatalog) -> GameProfile:
    """用 areainfo 覆盖大厅/房间 OCR 目标与 room_id 映射。"""
    room_targets: Dict[str, OcrClickTarget] = {}
    tier_to_room_id: Dict[str, int] = {}
    room_id_to_tier: Dict[int, str] = {}

    for room_id, nav in catalog.rooms.items():
        if nav.room_name:
            room_targets[str(room_id)] = OcrClickTarget(text=nav.room_name)
            tier_to_room_id[nav.room_name] = room_id
            room_id_to_tier[room_id] = nav.room_name

    default_hall: Optional[OcrClickTarget] = None
    hall_names = sorted(set(catalog.halls.values()))
    if len(hall_names) == 1:
        default_hall = OcrClickTarget(text=hall_names[0])

    game.room_targets = room_targets
    game.tier_to_room_id = tier_to_room_id
    game.room_id_to_tier = room_id_to_tier
    if default_hall is not None and game.hall is None:
        game.hall = default_hall
    game.extra = {
        **game.extra,
        "areainfo_appcode": catalog.appcode,
        "areainfo_halls": catalog.halls,
    }
    return game


def resolve_hall_and_room_targets(
    *,
    game: GameProfile,
    catalog: Optional[AreaCatalog],
    actor_room_id: int,
    actor_hall: Optional[str] = None,
) -> tuple[Optional[OcrClickTarget], OcrClickTarget]:
    """按 areainfo 顺序：先 hall 再 room。"""
    hall_target: Optional[OcrClickTarget] = None
    actor_hall_token = (actor_hall or "").strip()
    if actor_hall_token and actor_hall_token.lower() not in ("none", "null"):
        hall_target = OcrClickTarget(text=actor_hall_token)
    elif catalog is not None:
        hall_target = catalog.hall_target_for_room(actor_room_id)
    elif game.hall is not None and game.hall.text:
        hall_target = game.hall

    room_target: Optional[OcrClickTarget] = None
    if catalog is not None:
        room_target = catalog.room_target_for_room(actor_room_id)
    if room_target is None:
        room_target = game.resolve_room_target(actor_room_id)
    if room_target is None:
        tier = game.room_id_to_tier.get(actor_room_id, str(actor_room_id))
        room_target = OcrClickTarget(text=tier)

    return hall_target, room_target


def list_primary_abbr_appcodes(
    *,
    excel_path: Optional[str] = None,
    json_path: Optional[str] = None,
) -> List[Dict[str, str]]:
    from MappingRobots.core.game_catalog import load_games_catalog

    from pathlib import Path

    entries = load_games_catalog(
        excel_path=Path(excel_path) if excel_path else None,
        json_path=Path(json_path) if json_path else None,
    )
    rows: List[Dict[str, str]] = []
    for entry in entries:
        rows.append(
            {
                "abbr": entry.abbr,
                "display_name": entry.display_name,
                "appcode": entry.appcode or entry.abbr,
                "game_id": str(entry.game_id or ""),
            }
        )
    return rows
