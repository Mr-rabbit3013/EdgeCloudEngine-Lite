from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional

from MappingRobots.core.models import GameProfile, OcrClickTarget


_PACKAGE_DIR = Path(__file__).resolve().parents[1]
DEFAULT_CATALOG_JSON = _PACKAGE_DIR / "config" / "games_catalog.json"
DEFAULT_GAME_CONFIG_DIR = _PACKAGE_DIR / "config" / "games"


@dataclass
class GameCatalogEntry:
    game_id: int
    abbr: str
    display_name: str
    appcode: str = ""
    is_primary_abbr: bool = True
    raw: Dict[str, Any] = None


def _normalize_yes(value: Any) -> bool:
    text = str(value or "").strip().lower()
    return text in {"是", "yes", "y", "true", "1"}


def load_games_from_excel(path: Path) -> List[GameCatalogEntry]:
    try:
        from openpyxl import load_workbook
    except ImportError as exc:
        raise RuntimeError("读取 Excel 需要 openpyxl: pip install openpyxl") from exc

    wb = load_workbook(path, read_only=True, data_only=True)
    entries: List[GameCatalogEntry] = []

    for sheet_name in wb.sheetnames:
        ws = wb[sheet_name]
        rows = list(ws.iter_rows(values_only=True))
        if not rows:
            continue
        headers = [str(h).strip() if h is not None else "" for h in rows[0]]
        idx = {h: i for i, h in enumerate(headers) if h}

        abbr_col = next((idx[k] for k in idx if k in {"缩写", "主缩写", "游戏缩写", "abbr"}), None)
        name_col = next((idx[k] for k in idx if k in {"游戏名称", "名称", "display_name", "name"}), None)
        id_col = next((idx[k] for k in idx if k in {"游戏Id", "游戏ID", "game_id", "Id", "ID", "应用Id", "应用ID"}), None)
        appcode_col = next((idx[k] for k in idx if k in {"应用Id", "应用ID", "appcode", "AppCode"}), None)
        primary_col = idx.get("主缩写")

        if abbr_col is None and name_col is None:
            continue

        for row in rows[1:]:
            if not row or all(v is None or str(v).strip() == "" for v in row):
                continue
            if primary_col is not None and not _normalize_yes(row[primary_col]):
                continue
            abbr = str(row[abbr_col]).strip() if abbr_col is not None and row[abbr_col] is not None else ""
            name = str(row[name_col]).strip() if name_col is not None and row[name_col] is not None else abbr
            game_id = 0
            if id_col is not None and row[id_col] is not None:
                try:
                    game_id = int(float(row[id_col]))
                except (TypeError, ValueError):
                    game_id = 0
            if not abbr and not name:
                continue
            appcode = ""
            if appcode_col is not None and row[appcode_col] is not None:
                appcode = str(row[appcode_col]).strip()
            elif id_col is not None and row[id_col] is not None and abbr_col is None:
                appcode = str(row[id_col]).strip()
            entries.append(
                GameCatalogEntry(
                    game_id=game_id,
                    abbr=abbr or name,
                    display_name=name or abbr,
                    appcode=appcode or abbr or name,
                    is_primary_abbr=True,
                    raw={headers[i]: row[i] for i in range(len(headers)) if i < len(row)},
                )
            )
    wb.close()
    return entries


def load_games_catalog(
    *,
    excel_path: Optional[Path] = None,
    json_path: Optional[Path] = None,
) -> List[GameCatalogEntry]:
    json_path = json_path or DEFAULT_CATALOG_JSON
    if excel_path and excel_path.is_file():
        try:
            entries = load_games_from_excel(excel_path)
            if entries:
                return entries
        except Exception:
            pass

    if json_path.is_file():
        raw = json.loads(json_path.read_text(encoding="utf-8"))
        games = raw.get("games") or raw
        entries: List[GameCatalogEntry] = []
        if isinstance(games, list):
            for item in games:
                if not isinstance(item, dict):
                    continue
                if "主缩写" in item and not _normalize_yes(item.get("主缩写")):
                    continue
                entries.append(
                    GameCatalogEntry(
                        game_id=int(item.get("game_id", item.get("游戏Id", 0)) or 0),
                        abbr=str(item.get("abbr", item.get("缩写", ""))).strip(),
                        display_name=str(item.get("display_name", item.get("游戏名称", ""))).strip(),
                        appcode=str(item.get("appcode", item.get("应用Id", item.get("abbr", "")))).strip(),
                        is_primary_abbr=True,
                        raw=item,
                    )
                )
        return [e for e in entries if e.abbr]
    return []


def resolve_catalog_appcode(game_abbr: str, *, excel_path: Optional[Path] = None) -> str:
    for entry in load_games_catalog(excel_path=excel_path):
        if entry.abbr == game_abbr:
            return entry.appcode or entry.abbr
    return game_abbr


def load_game_profile(abbr: str, config_dir: Optional[Path] = None) -> GameProfile:
    config_dir = config_dir or DEFAULT_GAME_CONFIG_DIR
    path = config_dir / f"{abbr}.json"
    if not path.is_file():
        raise FileNotFoundError(f"游戏配置不存在: {path}")
    raw = json.loads(path.read_text(encoding="utf-8"))

    nav_raw = raw.get("nav") if isinstance(raw.get("nav"), dict) else {}
    hall_raw = nav_raw.get("hall", raw.get("hall"))
    hall = OcrClickTarget.from_dict(hall_raw) if hall_raw else None
    if isinstance(hall_raw, dict) and hall_raw.get("skip"):
        hall = None

    halls: Dict[str, OcrClickTarget] = {}
    halls_raw = nav_raw.get("halls", raw.get("halls")) or {}
    if isinstance(halls_raw, dict):
        for key, val in halls_raw.items():
            if isinstance(val, dict) and val.get("skip"):
                continue
            target = OcrClickTarget.from_dict(val) if isinstance(val, dict) else OcrClickTarget(text=str(val).strip())
            if target is not None:
                halls[str(key)] = target

    room_targets: Dict[str, OcrClickTarget] = {}
    rooms_raw = nav_raw.get("rooms", raw.get("room_targets")) or {}
    if isinstance(rooms_raw, dict):
        for key, val in rooms_raw.items():
            target = OcrClickTarget.from_dict(val)
            if target:
                room_targets[str(key)] = target

    tier_to_room_id = {str(k): int(v) for k, v in (raw.get("tier_to_room_id") or {}).items()}
    room_id_to_tier = {int(k): str(v) for k, v in (raw.get("room_id_to_tier") or {}).items()}
    if not room_id_to_tier and tier_to_room_id:
        room_id_to_tier = {v: k for k, v in tier_to_room_id.items()}

    start_play_button_text = str(raw.get("start_play_button_text", "开始玩")).strip()
    start_play_button_texts: List[str] = []
    texts_raw = raw.get("start_play_button_texts")
    if isinstance(texts_raw, list):
        for item in texts_raw:
            token = str(item).strip()
            if token and token not in start_play_button_texts:
                start_play_button_texts.append(token)
    elif start_play_button_text:
        start_play_button_texts = [start_play_button_text]
    start_play_button = OcrClickTarget.from_dict(raw.get("start_play_button"))

    profile = GameProfile(
        game_id=int(raw.get("game_id", 0)),
        abbr=str(raw.get("abbr", abbr)),
        display_name=str(raw.get("display_name", abbr)),
        search_keyword=str(raw.get("search_keyword", raw.get("display_name", abbr))),
        game_match_text=str(raw.get("game_match_text", "")),
        start_play_button_text=start_play_button_text or "开始玩",
        start_play_button_texts=start_play_button_texts,
        start_play_button=start_play_button,
        hall=hall,
        halls=halls,
        room_targets=room_targets,
        tier_to_room_id=tier_to_room_id,
        room_id_to_tier=room_id_to_tier,
        match_button_text=str(raw.get("match_button_text", "快速开始")),
        extra={k: v for k, v in raw.items() if k not in {
            "game_id", "abbr", "display_name", "search_keyword", "game_match_text",
            "start_play_button_text", "start_play_button_texts", "start_play_button",
            "nav", "hall", "halls", "room_targets", "tier_to_room_id",
            "room_id_to_tier", "match_button_text",
        }},
    )
    return profile
