from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from MappingRobots.core.models import CaseExpect, MirrorCase

logger = logging.getLogger(__name__)

IN_GAME_KEYWORDS = ["出牌", "要不起", "理牌", "叫地主", "扣底"]


@dataclass
class DeviceTimeline:
    device: str
    room_id: int
    states: List[Dict[str, Any]] = field(default_factory=list)
    first_in_game_sec: Optional[float] = None


@dataclass
class AssertionResult:
    ok: bool
    outcome_expected: str
    outcome_actual: str
    message: str
    timeline: List[Dict[str, Any]] = field(default_factory=list)
    table_sync: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "ok": self.ok,
            "outcome_expected": self.outcome_expected,
            "outcome_actual": self.outcome_actual,
            "message": self.message,
            "timeline": self.timeline,
            "table_sync": self.table_sync,
        }


def _ocr_has_in_game(texts: List[str]) -> bool:
    joined = "\n".join(texts)
    return any(k in joined for k in IN_GAME_KEYWORDS)


def evaluate_case(
    case: MirrorCase,
    device_reports: Dict[str, Dict[str, Any]],
) -> AssertionResult:
    expect = case.expect
    timelines: List[DeviceTimeline] = []

    for device, report in device_reports.items():
        room_id = int(report.get("room_id", 0))
        tl = DeviceTimeline(device=device, room_id=room_id)
        polls = report.get("polls") or []
        for poll in polls:
            t = float(poll.get("t", 0))
            texts = poll.get("texts") or []
            state = "in_game" if _ocr_has_in_game(texts) else str(poll.get("state", "unknown"))
            tl.states.append({"t": t, "state": state})
            if state == "in_game" and tl.first_in_game_sec is None:
                tl.first_in_game_sec = t
        timelines.append(tl)

    in_game = [tl for tl in timelines if tl.first_in_game_sec is not None]
    rooms = {tl.room_id for tl in in_game if tl.room_id}
    sync_delta = 0.0
    if len(in_game) >= 2:
        times = sorted(tl.first_in_game_sec for tl in in_game if tl.first_in_game_sec is not None)
        sync_delta = times[-1] - times[0]

    table_sync = {
        "first_in_game_sec": {tl.device: tl.first_in_game_sec for tl in in_game},
        "sync_delta_sec": sync_delta,
        "distinct_rooms": sorted(rooms),
    }

    outcome_actual = _resolve_outcome(
        expect=expect,
        in_game_count=len(in_game),
        distinct_rooms=len(rooms),
        sync_delta=sync_delta,
        device_reports=device_reports,
    )

    ok = outcome_actual == expect.outcome
    message = f"expected={expect.outcome} actual={outcome_actual} in_game={len(in_game)} rooms={sorted(rooms)}"

    flat_timeline: List[Dict[str, Any]] = []
    for tl in timelines:
        for s in tl.states:
            flat_timeline.append({"device": tl.device, "room": tl.room_id, **s})

    return AssertionResult(
        ok=ok,
        outcome_expected=expect.outcome,
        outcome_actual=outcome_actual,
        message=message,
        timeline=flat_timeline,
        table_sync=table_sync,
    )


def _resolve_outcome(
    *,
    expect: CaseExpect,
    in_game_count: int,
    distinct_rooms: int,
    sync_delta: float,
    device_reports: Dict[str, Dict[str, Any]],
) -> str:
    if in_game_count >= expect.min_in_game_devices and distinct_rooms >= expect.min_distinct_rooms:
        if sync_delta <= expect.sync_window_sec:
            if expect.outcome == "mate_robot":
                for report in device_reports.values():
                    texts = "\n".join(report.get("last_texts") or [])
                    if "机器人" in texts or "陪玩" in texts:
                        return "mate_robot"
                return "still_matching"
            return "mirror_matched" if distinct_rooms >= 2 else "normal_game"

    if in_game_count >= 4 and distinct_rooms == 1:
        return "normal_game"
    if in_game_count == 0:
        return "still_matching"
    if distinct_rooms < 2:
        return "no_mirror"
    return "partial_match"
