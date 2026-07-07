from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple


@dataclass
class OcrClickTarget:
    """大厅/房间 OCR 点击目标：优先 OCR 文本，其次固定坐标或比例坐标。"""

    text: str = ""
    click_point: Optional[Tuple[int, int]] = None
    click_ratio: Optional[Tuple[float, float]] = None
    ocr_region: Optional[Tuple[int, int, int, int]] = None
    hall_key: str = ""

    @classmethod
    def from_dict(cls, raw: Any) -> Optional["OcrClickTarget"]:
        if not isinstance(raw, dict):
            return None
        if raw.get("skip"):
            return None
        text = str(raw.get("text", "")).strip()
        point = raw.get("click_point")
        ratio = raw.get("click_ratio")
        region = raw.get("ocr_region")
        cp: Optional[Tuple[int, int]] = None
        cr: Optional[Tuple[float, float]] = None
        reg: Optional[Tuple[int, int, int, int]] = None
        if isinstance(point, (list, tuple)) and len(point) >= 2:
            cp = (int(point[0]), int(point[1]))
        if isinstance(ratio, (list, tuple)) and len(ratio) >= 2:
            cr = (float(ratio[0]), float(ratio[1]))
        if isinstance(region, (list, tuple)) and len(region) >= 4:
            reg = (int(region[0]), int(region[1]), int(region[2]), int(region[3]))
        if not text and not cp and not cr:
            return None
        hall_key = str(raw.get("hall_key", raw.get("hall", ""))).strip()
        return cls(text=text, click_point=cp, click_ratio=cr, ocr_region=reg, hall_key=hall_key)


@dataclass
class GameProfile:
    game_id: int
    abbr: str
    display_name: str
    search_keyword: str
    game_match_text: str
    start_play_button_text: str = "开始玩"
    start_play_button_texts: List[str] = field(default_factory=list)
    start_play_button: Optional[OcrClickTarget] = None
    hall: Optional[OcrClickTarget] = None
    halls: Dict[str, OcrClickTarget] = field(default_factory=dict)
    room_targets: Dict[str, OcrClickTarget] = field(default_factory=dict)
    tier_to_room_id: Dict[str, int] = field(default_factory=dict)
    room_id_to_tier: Dict[int, str] = field(default_factory=dict)
    match_button_text: str = "快速开始"
    extra: Dict[str, Any] = field(default_factory=dict)

    def resolve_room_target(self, room_id: int) -> Optional[OcrClickTarget]:
        key = str(room_id)
        if key in self.room_targets:
            return self.room_targets[key]
        tier = self.room_id_to_tier.get(room_id, "")
        if tier and tier in self.room_targets:
            return self.room_targets[tier]
        if tier:
            return OcrClickTarget(text=tier)
        return None


@dataclass
class CaseActor:
    device: str
    account: str
    room_id: int
    enter_at_sec: float = 0.0
    hall: Optional[str] = None
    room_text: Optional[str] = None

    @classmethod
    def from_dict(cls, raw: dict) -> "CaseActor":
        hall_raw = raw.get("hall")
        hall: Optional[str] = None
        if hall_raw is not None:
            token = str(hall_raw).strip()
            if token and token.lower() not in ("none", "null"):
                hall = token
        room_text_raw = raw.get("room_text", raw.get("room_ocr"))
        room_text: Optional[str] = None
        if room_text_raw is not None:
            token = str(room_text_raw).strip()
            if token and token.lower() not in ("none", "null"):
                room_text = token
        return cls(
            device=str(raw.get("device", "")),
            account=str(raw.get("account", "")),
            room_id=int(raw.get("room", raw.get("room_id", 0))),
            enter_at_sec=float(raw.get("enter_at_sec", 0.0)),
            hall=hall,
            room_text=room_text,
        )


@dataclass
class CaseExpect:
    outcome: str
    sync_window_sec: float = 5.0
    min_distinct_rooms: int = 2
    min_in_game_devices: int = 4
    max_wait_sec: float = 120.0
    robot_nick_prefix: Optional[str] = None
    priority_room_first: Optional[int] = None
    extra: Dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_dict(cls, raw: dict) -> "CaseExpect":
        return cls(
            outcome=str(raw.get("outcome", "mirror_matched")),
            sync_window_sec=float(raw.get("sync_window_sec", 5.0)),
            min_distinct_rooms=int(raw.get("min_distinct_rooms", 2)),
            min_in_game_devices=int(raw.get("min_in_game_devices", 4)),
            max_wait_sec=float(raw.get("max_wait_sec", 120.0)),
            robot_nick_prefix=raw.get("robot_nick_prefix"),
            priority_room_first=int(raw["priority_room_first"]) if raw.get("priority_room_first") else None,
            extra={k: v for k, v in raw.items() if k not in {
                "outcome", "sync_window_sec", "min_distinct_rooms",
                "min_in_game_devices", "max_wait_sec", "robot_nick_prefix", "priority_room_first",
            }},
        )


@dataclass
class MirrorCase:
    case_id: str
    title: str
    module: str
    source_xmind: str
    ini_override: Dict[str, Any] = field(default_factory=dict)
    ini_template: str = ""
    actors: List[CaseActor] = field(default_factory=list)
    expect: CaseExpect = field(default_factory=lambda: CaseExpect(outcome="mirror_matched"))
    tags: List[str] = field(default_factory=list)
    automation: str = "auto"

    @classmethod
    def from_dict(cls, raw: dict) -> "MirrorCase":
        actors = [CaseActor.from_dict(a) for a in (raw.get("actors") or []) if isinstance(a, dict)]
        expect_raw = raw.get("expect") or {}
        return cls(
            case_id=str(raw.get("id", raw.get("case_id", ""))),
            title=str(raw.get("title", "")),
            module=str(raw.get("module", "")),
            source_xmind=str(raw.get("source_xmind", "")),
            ini_override=dict(raw.get("ini_override") or {}),
            ini_template=str(raw.get("ini_template", "")),
            actors=actors,
            expect=CaseExpect.from_dict(expect_raw if isinstance(expect_raw, dict) else {}),
            tags=[str(x) for x in (raw.get("tags") or [])],
            automation=str(raw.get("automation", "auto")),
        )
