from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, Optional

from MappingRobots.core.models import CaseActor, GameProfile, OcrClickTarget


@dataclass
class NavConfig:
    """大厅/房间 OCR 导航：完全由配置与传参决定，执行期不查 areainfo。"""

    default_hall: Optional[OcrClickTarget] = None
    halls: Dict[str, OcrClickTarget] = field(default_factory=dict)
    rooms: Dict[str, OcrClickTarget] = field(default_factory=dict)

    @classmethod
    def from_dict(cls, raw: Optional[Dict[str, Any]]) -> "NavConfig":
        if not raw:
            return cls()
        default_hall = _parse_hall(raw.get("hall") or raw.get("default_hall"))
        halls: Dict[str, OcrClickTarget] = {}
        for key, val in (raw.get("halls") or {}).items():
            target = _parse_hall(val) if isinstance(val, dict) else OcrClickTarget(text=str(val).strip())
            if target is not None:
                halls[str(key)] = target
        rooms: Dict[str, OcrClickTarget] = {}
        room_raw = raw.get("rooms") or raw.get("room_targets") or {}
        for key, val in room_raw.items():
            target = OcrClickTarget.from_dict(val) if isinstance(val, dict) else OcrClickTarget(text=str(val).strip())
            if target is not None:
                rooms[str(key)] = target
        return cls(default_hall=default_hall, halls=halls, rooms=rooms)

    def to_dict(self) -> Dict[str, Any]:
        payload: Dict[str, Any] = {}
        if self.default_hall is not None:
            payload["hall"] = _hall_to_dict(self.default_hall)
        if self.halls:
            payload["halls"] = {k: _hall_to_dict(v) for k, v in self.halls.items()}
        if self.rooms:
            payload["rooms"] = {k: _target_to_dict(v) for k, v in self.rooms.items()}
        return payload

    @classmethod
    def from_game_profile(cls, game: GameProfile) -> "NavConfig":
        rooms = dict(game.room_targets)
        for room_id, tier in game.room_id_to_tier.items():
            key = str(room_id)
            if key not in rooms and tier:
                rooms[key] = OcrClickTarget(text=tier)
        return cls(default_hall=game.hall, halls=dict(game.halls), rooms=rooms)


def merge_nav(*configs: NavConfig) -> NavConfig:
    merged = NavConfig()
    for cfg in configs:
        if cfg.default_hall is not None:
            merged.default_hall = cfg.default_hall
        merged.halls.update(cfg.halls)
        merged.rooms.update(cfg.rooms)
    return merged


def resolve_nav_targets(
    nav: NavConfig,
    *,
    actor: CaseActor,
    game: Optional[GameProfile] = None,
) -> tuple[Optional[OcrClickTarget], OcrClickTarget]:
    """解析 hall / room OCR 目标，优先级：actor 传参 > nav 配置 > game 配置。"""
    room_id = int(actor.room_id)
    room_key = str(room_id)

    room_target = _resolve_room(nav, actor, game, room_key)
    hall_target = _resolve_hall(nav, actor, game, room_key, room_target)
    return hall_target, room_target


def _resolve_room(
    nav: NavConfig,
    actor: CaseActor,
    game: Optional[GameProfile],
    room_key: str,
) -> OcrClickTarget:
    actor_room_text = (actor.room_text or "").strip()
    if actor_room_text and actor_room_text.lower() not in ("none", "null"):
        return OcrClickTarget(text=actor_room_text)

    if room_key in nav.rooms:
        return nav.rooms[room_key]

    if game is not None:
        resolved = game.resolve_room_target(int(room_key))
        if resolved is not None:
            return resolved

    raise ValueError(f"房间 {room_key} 未配置 OCR 目标，请在 games/*.json 的 room_targets 或 actor.room_text 中指定")


def _resolve_hall(
    nav: NavConfig,
    actor: CaseActor,
    game: Optional[GameProfile],
    room_key: str,
    room_target: OcrClickTarget,
) -> Optional[OcrClickTarget]:
    actor_hall = (actor.hall or "").strip()
    if actor_hall and actor_hall.lower() not in ("none", "null"):
        if actor_hall in nav.halls:
            return _hall_unless_skip(nav.halls[actor_hall])
        return OcrClickTarget(text=actor_hall)

    room_hall_key = _room_hall_key(room_target)
    if room_hall_key and room_hall_key in nav.halls:
        return _hall_unless_skip(nav.halls[room_hall_key])

    if nav.default_hall is not None:
        return _hall_unless_skip(nav.default_hall)

    if game is not None and game.hall is not None:
        return _hall_unless_skip(game.hall)

    return None


def _room_hall_key(target: OcrClickTarget) -> str:
    return (target.hall_key or "").strip()


def _hall_unless_skip(target: OcrClickTarget) -> Optional[OcrClickTarget]:
    if not target.text and not target.click_point and not target.click_ratio:
        return None
    return target


def _parse_hall(raw: Any) -> Optional[OcrClickTarget]:
    if raw is None:
        return None
    if isinstance(raw, dict):
        if raw.get("skip"):
            return None
        return OcrClickTarget.from_dict(raw)
    text = str(raw).strip()
    if not text or text.lower() in ("none", "null"):
        return None
    return OcrClickTarget(text=text)


def _hall_to_dict(target: OcrClickTarget) -> Dict[str, Any]:
    data = _target_to_dict(target)
    hall_key = getattr(target, "hall_key", None)
    if hall_key:
        data["hall_key"] = hall_key
    return data


def _target_to_dict(target: OcrClickTarget) -> Dict[str, Any]:
    data: Dict[str, Any] = {}
    if target.text:
        data["text"] = target.text
    if target.click_point:
        data["click_point"] = list(target.click_point)
    if target.click_ratio:
        data["click_ratio"] = list(target.click_ratio)
    if target.ocr_region:
        data["ocr_region"] = list(target.ocr_region)
    hall_key = getattr(target, "hall_key", None)
    if hall_key:
        data["hall_key"] = hall_key
    return data
