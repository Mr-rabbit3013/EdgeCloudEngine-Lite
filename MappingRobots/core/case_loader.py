from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List, Optional

from MappingRobots.core.models import MirrorCase

_PACKAGE_DIR = Path(__file__).resolve().parents[1]
DEFAULT_CASES_DIR = _PACKAGE_DIR / "cases"


def case_to_dict(case: MirrorCase) -> Dict[str, Any]:
    return {
        "id": case.case_id,
        "title": case.title,
        "module": case.module,
        "source_xmind": case.source_xmind,
        "ini_template": case.ini_template,
        "ini_override": case.ini_override,
        "automation": case.automation,
        "tags": case.tags,
        "actors": [
            {
                "device": a.device,
                "account": a.account,
                "room": a.room_id,
                "enter_at_sec": a.enter_at_sec,
                "hall": a.hall,
            }
            for a in case.actors
        ],
        "expect": {
            "outcome": case.expect.outcome,
            "sync_window_sec": case.expect.sync_window_sec,
            "min_distinct_rooms": case.expect.min_distinct_rooms,
            "min_in_game_devices": case.expect.min_in_game_devices,
            "max_wait_sec": case.expect.max_wait_sec,
            "robot_nick_prefix": case.expect.robot_nick_prefix,
            "priority_room_first": case.expect.priority_room_first,
            **case.expect.extra,
        },
    }


def save_cases(cases: List[MirrorCase], path: Path) -> None:
    payload = {
        "cases": [case_to_dict(c) for c in cases],
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def load_cases_file(path: Path) -> List[MirrorCase]:
    raw = json.loads(path.read_text(encoding="utf-8"))
    items = raw.get("cases") or raw
    if not isinstance(items, list):
        raise ValueError(f"无效用例文件: {path}")
    cases = [MirrorCase.from_dict(item) for item in items if isinstance(item, dict)]
    seen: set[str] = set()
    for case in cases:
        if not case.case_id:
            raise ValueError(f"用例缺少 case_id: {path}")
        if case.case_id in seen:
            raise ValueError(f"重复 case_id: {case.case_id} in {path}")
        seen.add(case.case_id)
    return cases


def load_case(game_abbr: str, case_id: str, cases_dir: Optional[Path] = None) -> MirrorCase:
    cases_dir = cases_dir or DEFAULT_CASES_DIR
    for path in sorted(cases_dir.glob(f"{game_abbr}*.json")):
        for case in load_cases_file(path):
            if case.case_id == case_id:
                return case
    raise KeyError(f"未找到用例 {game_abbr}/{case_id}")


def load_suite(game_abbr: str, module: str = "", cases_dir: Optional[Path] = None) -> List[MirrorCase]:
    cases_dir = cases_dir or DEFAULT_CASES_DIR
    out: List[MirrorCase] = []
    for path in sorted(cases_dir.glob(f"{game_abbr}*.json")):
        for case in load_cases_file(path):
            if module and case.module != module:
                continue
            out.append(case)
    return out
