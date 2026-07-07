from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from MappingRobots.core.areainfo_client import fetch_areainfo, fix_mojibake_text, AreainfoSettings
from MappingRobots.core.models import CaseActor, GameProfile, OcrClickTarget

# room.name 含以下关键字时：先点大厅(hall)再点房间；否则只点房间
TIER_HALL_ROOM_MARKERS = ("初级场", "中级场", "高级场", "大师场")


def room_name_requires_hall(room_name: str) -> bool:
    name = fix_mojibake_text(str(room_name or "").strip())
    return any(marker in name for marker in TIER_HALL_ROOM_MARKERS)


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


def export_nav_config_from_areainfo(catalog: "AreaCatalog") -> Dict[str, Any]:
    """将 areainfo 转为 games/*.json 可用的 nav 配置（供 --sync-nav 写入，执行期不自动拉取）。"""
    halls: Dict[str, Any] = {}
    for hall_id, hall_name in catalog.halls.items():
        halls[hall_id] = {"text": hall_name, "skip": True, "notes": "默认跳过；需点击时设 skip:false"}

    rooms: Dict[str, Any] = {}
    tier_to_room_id: Dict[str, int] = {}
    room_id_to_tier: Dict[int, str] = {}
    for room_id, nav in catalog.rooms.items():
        rooms[str(room_id)] = {
            "text": nav.room_name,
            "hall_key": nav.hall_id,
        }
        tier_to_room_id[nav.room_name] = room_id
        room_id_to_tier[room_id] = nav.room_name

    return {
        "nav": {
            "hall": {"skip": True},
            "halls": halls,
            "rooms": rooms,
        },
        "tier_to_room_id": tier_to_room_id,
        "room_id_to_tier": {str(k): v for k, v in room_id_to_tier.items()},
    }


def resolve_hall_and_room_targets(
    *,
    game: GameProfile,
    catalog: Optional[AreaCatalog],
    actor: CaseActor,
) -> tuple[Optional[OcrClickTarget], OcrClickTarget, Dict[str, Any]]:
    """根据 areainfo 动态决定：含场次关键字则 hall→room，否则仅 room。"""
    room_id = int(actor.room_id)
    meta: Dict[str, Any] = {"room_id": room_id, "hall_click": False, "source": "areainfo"}

    actor_room_text = (actor.room_text or "").strip()
    if actor_room_text and actor_room_text.lower() not in ("none", "null"):
        room_target = OcrClickTarget(text=actor_room_text)
        meta["source"] = "actor.room_text"
    elif catalog is not None:
        room_target = catalog.room_target_for_room(room_id)
        if room_target is None:
            raise ValueError(f"areainfo 中未找到 room_id={room_id}")
        meta["room_name"] = room_target.text
    else:
        room_target = game.resolve_room_target(room_id)
        if room_target is None:
            tier = game.room_id_to_tier.get(room_id, str(room_id))
            room_target = OcrClickTarget(text=tier)
        meta["source"] = "game_config"

    actor_hall = (actor.hall or "").strip()
    if actor_hall and actor_hall.lower() not in ("none", "null"):
        hall_target: Optional[OcrClickTarget] = OcrClickTarget(text=actor_hall)
        meta["hall_click"] = True
        meta["hall_reason"] = "actor.hall"
        meta["hall_name"] = actor_hall
        return hall_target, room_target, meta

    if room_name_requires_hall(room_target.text):
        meta["hall_click"] = True
        meta["hall_reason"] = "tier_marker_in_room_name"
        if catalog is not None:
            hall_target = catalog.hall_target_for_room(room_id)
            if hall_target is not None:
                meta["hall_name"] = hall_target.text
                return hall_target, room_target, meta
        if game.hall is not None and game.hall.text:
            meta["hall_name"] = game.hall.text
            return game.hall, room_target, meta
        raise ValueError(
            f"房间 {room_target.text!r} 含场次关键字需点大厅，但 areainfo/配置中无 hall"
        )

    meta["hall_reason"] = "tier_marker_absent_skip_hall"
    return None, room_target, meta


def preview_nav_for_case(
    catalog: AreaCatalog,
    case: Any,
    *,
    game: Optional[GameProfile] = None,
) -> List[Dict[str, Any]]:
    game = game or GameProfile(
        game_id=0, abbr="", display_name="", search_keyword="", game_match_text=""
    )
    rows: List[Dict[str, Any]] = []
    for actor in case.actors:
        _, _, meta = resolve_hall_and_room_targets(game=game, catalog=catalog, actor=actor)
        rows.append({"device": actor.device, "account": actor.account, **meta})
    return rows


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
