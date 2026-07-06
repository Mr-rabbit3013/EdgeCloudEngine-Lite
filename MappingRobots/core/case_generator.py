from __future__ import annotations

from itertools import product
from typing import Dict, List, Optional, Tuple

from MappingRobots.core.mirror_config import MirrorRobotConfig
from MappingRobots.core.models import CaseActor, CaseExpect, MirrorCase

TIER_NAMES = ("初级房", "中级房", "高级房", "大师房")
PLAYER_SPLITS = ((1, 3), (2, 2), (3, 1))


def _tier_label(room_id: int, tier_map: Dict[int, str]) -> str:
    return tier_map.get(room_id, str(room_id))


def _assign_actors(
    room_counts: Dict[int, int],
    *,
    enter_at_sec: float = 0.0,
    stagger: Optional[Dict[int, float]] = None,
) -> List[CaseActor]:
    stagger = stagger or {}
    devices = ["mumu-0", "mumu-1", "mumu-2", "mumu-3"]
    accounts = ["acc_a", "acc_b", "acc_c", "acc_d"]
    actors: List[CaseActor] = []
    idx = 0
    for room_id, count in room_counts.items():
        for _ in range(count):
            if idx >= len(devices):
                break
            actors.append(
                CaseActor(
                    device=devices[idx],
                    account=accounts[idx],
                    room_id=room_id,
                    enter_at_sec=float(stagger.get(room_id, enter_at_sec)),
                )
            )
            idx += 1
    return actors


def _room_counts(passive: int, active: int, split: Tuple[int, int]) -> Dict[int, int]:
    p_cnt, a_cnt = split
    return {passive: p_cnt, active: a_cnt}


def generate_m1_cases(cfg: MirrorRobotConfig, tier_map: Dict[int, str]) -> List[MirrorCase]:
    cases: List[MirrorCase] = []
    seq = 1
    passive_ids = sorted(cfg.passive_room_ids)
    request_ids = sorted(cfg.request_room_ids)

    if not passive_ids or not request_ids:
        return cases

    primary_passive = passive_ids[0]

    for request_id in request_ids:
        if request_id == primary_passive:
            continue
        for split in PLAYER_SPLITS:
            case_id = f"m1_{seq:03d}"
            seq += 1
            p_label = _tier_label(primary_passive, tier_map)
            r_label = _tier_label(request_id, tier_map)
            cases.append(
                MirrorCase(
                    case_id=case_id,
                    title=f"{p_label}×{split[0]}+{r_label}×{split[1]} 镜像局",
                    module="M1",
                    source_xmind="§1 一对多 被动→主动",
                    actors=_assign_actors(_room_counts(primary_passive, request_id, split)),
                    expect=CaseExpect(outcome="mirror_matched"),
                    tags=["topology", "1-to-n"],
                )
            )

    top = cfg.top_priority_request_room() or (max(request_ids) if request_ids else None)
    if top:
        for passive_id in passive_ids:
            if passive_id == top:
                continue
            for split in PLAYER_SPLITS:
                case_id = f"m1_{seq:03d}"
                seq += 1
                cases.append(
                    MirrorCase(
                        case_id=case_id,
                        title=f"多对1 {_tier_label(passive_id, tier_map)}→{_tier_label(top, tier_map)} {split[0]}+{split[1]}",
                        module="M1",
                        source_xmind="§1 多对1",
                        actors=_assign_actors(_room_counts(passive_id, top, split)),
                        expect=CaseExpect(outcome="mirror_matched"),
                        tags=["topology", "n-to-1"],
                    )
                )

    if len(request_ids) >= 2:
        r1, r2 = request_ids[0], request_ids[1]
        cases.append(
            MirrorCase(
                case_id=f"m1_{seq:03d}",
                title=f"无被动 { _tier_label(r1, tier_map)}+{_tier_label(r2, tier_map)} 不应镜像",
                module="M1",
                source_xmind="§1 仅主动房",
                actors=_assign_actors({r1: 2, r2: 2}),
                expect=CaseExpect(outcome="no_mirror", min_distinct_rooms=1),
                tags=["topology", "negative"],
            )
        )
        seq += 1

    return cases


def generate_m2_cases(cfg: MirrorRobotConfig, tier_map: Dict[int, str]) -> List[MirrorCase]:
    cases: List[MirrorCase] = []
    seq = 1
    if not cfg.request_room_ids:
        return cases
    main_room = sorted(cfg.request_room_ids)[0]
    passive = sorted(cfg.passive_room_ids)[0] if cfg.passive_room_ids else None

    cases.append(
        MirrorCase(
            case_id=f"m2_{seq:03d}",
            title="Enable=0 主房4真人普通局",
            module="M2",
            source_xmind="§2 Enable=0 主4人",
            ini_override={f"RequestRoom_{main_room}": {"Enable": "0"}},
            actors=_assign_actors({main_room: 4}),
            expect=CaseExpect(outcome="normal_game", min_distinct_rooms=1),
            tags=["enable"],
        )
    )
    seq += 1

    if passive:
        cases.append(
            MirrorCase(
                case_id=f"m2_{seq:03d}",
                title="Enable=0 主2+被2 不开镜像",
                module="M2",
                source_xmind="§2 Enable=0 主2被2",
                ini_override={f"RequestRoom_{main_room}": {"Enable": "0"}},
                actors=_assign_actors({main_room: 2, passive: 2}),
                expect=CaseExpect(outcome="no_mirror"),
                tags=["enable"],
            )
        )
        seq += 1

    cases.append(
        MirrorCase(
            case_id=f"m2_{seq:03d}",
            title="Enable 1→0 匹配中关闭",
            module="M2",
            source_xmind="§2 开→关",
            ini_template="enable_toggle_off",
            actors=_assign_actors({main_room: 2, passive: 2}) if passive else _assign_actors({main_room: 4}),
            expect=CaseExpect(outcome="no_mirror"),
            tags=["enable", "dynamic"],
            automation="semi",
        )
    )
    seq += 1

    cases.append(
        MirrorCase(
            case_id=f"m2_{seq:03d}",
            title="RobotType=2 陪玩镜像",
            module="M2",
            source_xmind="§2 RobotType=2",
            ini_override={f"RequestRoom_{main_room}": {"RobotType": "2"}},
            actors=_assign_actors({passive: 1, main_room: 3}) if passive else _assign_actors({main_room: 4}),
            expect=CaseExpect(outcome="mirror_matched", robot_nick_prefix="robot"),
            tags=["robot_type"],
        )
    )
    seq += 1

    if passive:
        cases.append(
            MirrorCase(
                case_id=f"m2_{seq:03d}",
                title="TimeOut 内被动进人触发镜像",
                module="M2",
                source_xmind="§2 TimeOut 被动@10s",
                ini_override={f"RequestRoom_{main_room}": {"TimeOut": "30000"}},
                actors=_assign_actors(
                    {main_room: 1, passive: 3},
                    stagger={main_room: 0.0, passive: 8.0},
                ),
                expect=CaseExpect(outcome="mirror_matched", max_wait_sec=180.0),
                tags=["timeout"],
            )
        )
        seq += 1

        cases.append(
            MirrorCase(
                case_id=f"m2_{seq:03d}",
                title="TimeOut 四玩家立即镜像",
                module="M2",
                source_xmind="§2 TimeOut 四玩家",
                ini_override={f"RequestRoom_{main_room}": {"TimeOut": "30000"}},
                actors=_assign_actors(
                    {main_room: 2, passive: 2},
                    stagger={main_room: 0.0, passive: 8.0},
                ),
                expect=CaseExpect(outcome="mirror_matched"),
                tags=["timeout"],
            )
        )
        seq += 1

        cases.append(
            MirrorCase(
                case_id=f"m2_{seq:03d}",
                title="TimeOutLongNeedRobot 3真人陪打",
                module="M2",
                source_xmind="§2 3真人陪打",
                ini_override={f"RequestRoom_{main_room}": {"TimeOutLongNeedRobot": "60000"}},
                actors=_assign_actors({main_room: 3, passive: 1}),
                expect=CaseExpect(outcome="mate_robot", min_distinct_rooms=1),
                tags=["mate_robot"],
            )
        )
        seq += 1

    cases.append(
        MirrorCase(
            case_id=f"m2_{seq:03d}",
            title="TimeOutLongNeedRobot 主房4真人",
            module="M2",
            source_xmind="§2 4真人普通",
            ini_override={f"RequestRoom_{main_room}": {"TimeOutLongNeedRobot": "60000"}},
            actors=_assign_actors({main_room: 4}),
            expect=CaseExpect(outcome="normal_game", min_distinct_rooms=1),
            tags=["mate_robot"],
        )
    )

    return cases


def generate_m3_cases(cfg: MirrorRobotConfig, tier_map: Dict[int, str]) -> List[MirrorCase]:
    cases: List[MirrorCase] = []
    seq = 1
    passive_ids = sorted(cfg.passive_room_ids)
    request_ids = sorted(cfg.request_room_ids)
    if not passive_ids or not request_ids:
        return cases

    main_passive = passive_ids[0]
    test_rooms = passive_ids + request_ids[:3]

    bout_profiles = [
        ("acc_bout_1", 1, {"724": "no_mirror", "1614": "no_mirror", "14536": "mirror_matched"}),
        ("acc_bout_2", 2, {"724": "no_mirror", "1614": "mirror_matched", "14536": "mirror_matched"}),
        ("acc_bout_3", 10, {"724": "mirror_matched", "1614": "mirror_matched", "14536": "mirror_matched"}),
    ]

    bout_ini = {}
    for rid in test_rooms:
        section = f"MirrorRoom_{rid}<{request_ids[-1]}>" if rid in passive_ids else f"RequestRoom_{rid}"
        if rid == test_rooms[0]:
            bout_ini.setdefault(f"MirrorRoom_{main_passive}<{request_ids[-1]}>", {})["BoutLimit_1"] = "50"
        bout_ini.setdefault(section, {})

    for acc, bout, _ in bout_profiles:
        for room_id in test_rooms:
            case_id = f"m3_{seq:03d}"
            seq += 1
            cases.append(
                MirrorCase(
                    case_id=case_id,
                    title=f"BoutLimit 账号{bout}局 房间{room_id}",
                    module="M3",
                    source_xmind="§3 BoutLimit",
                    ini_override={
                        f"MirrorRoom_{main_passive}<{request_ids[-1]}>": {"BoutLimit_1": "50"},
                        **{f"MirrorRoom_{main_passive}<{request_ids[-1]}>": {"BoutLimit_1": "50"}},
                    },
                    actors=[CaseActor(device="mumu-0", account=acc, room_id=room_id)],
                    expect=CaseExpect(outcome="mirror_matched", min_in_game_devices=1, min_distinct_rooms=1),
                    tags=["bout_limit"],
                    automation="semi",
                )
            )

    deposit_values = [1000, 5000, 10000]
    for dep in deposit_values:
        for room_id in test_rooms:
            case_id = f"m3_{seq:03d}"
            seq += 1
            cases.append(
                MirrorCase(
                    case_id=case_id,
                    title=f"DepositLimit 携银{dep} 房间{room_id}",
                    module="M3",
                    source_xmind="§3 DepositLimit",
                    ini_override={
                        f"MirrorRoom_{main_passive}<{request_ids[-1]}>": {"DepositLimit_1": "0"},
                    },
                    actors=[CaseActor(device="mumu-0", account=f"acc_dep_{dep}", room_id=room_id)],
                    expect=CaseExpect(outcome="mirror_matched", min_in_game_devices=1, min_distinct_rooms=1),
                    tags=["deposit_limit"],
                    automation="semi",
                )
            )

    win_profiles = [("acc_wr_0", 0), ("acc_wr_5", 5), ("acc_wr_50", 50)]
    for acc, wr in win_profiles:
        for room_id in test_rooms:
            case_id = f"m3_{seq:03d}"
            seq += 1
            cases.append(
                MirrorCase(
                    case_id=case_id,
                    title=f"WinRateLimit 胜率{wr}% 房间{room_id}",
                    module="M3",
                    source_xmind="§3 WinRateLimit",
                    actors=[CaseActor(device="mumu-0", account=acc, room_id=room_id)],
                    expect=CaseExpect(outcome="mirror_matched", min_in_game_devices=1, min_distinct_rooms=1),
                    tags=["winrate_limit"],
                    automation="semi",
                )
            )

    time_cases = [
        ("m3_time_in", "19:59", "mirror_matched"),
        ("m3_time_out", "20:01", "no_mirror"),
    ]
    for suffix, clock, outcome in time_cases:
        cases.append(
            MirrorCase(
                case_id=f"m3_{seq:03d}",
                title=f"Time 窗口 {clock}",
                module="M3",
                source_xmind="§3 Time",
                actors=[CaseActor(device="mumu-0", account="acc_time", room_id=main_passive)],
                expect=CaseExpect(outcome=outcome, min_in_game_devices=1, min_distinct_rooms=1),
                tags=["time", suffix],
                automation="semi",
            )
        )
        seq += 1

    return cases


def generate_m4_cases(cfg: MirrorRobotConfig, tier_map: Dict[int, str]) -> List[MirrorCase]:
    cases: List[MirrorCase] = []
    seq = 1
    if len(cfg.request_room_ids) < 2 or not cfg.passive_room_ids:
        return cases

    passive = sorted(cfg.passive_room_ids)[0]
    sorted_req = sorted(cfg.request_room_ids, key=lambda r: cfg.mirror_priority.get(r, 0), reverse=True)
    high, low = sorted_req[0], sorted_req[1]

    cases.append(
        MirrorCase(
            case_id=f"m4_{seq:03d}",
            title=f"优先级 {_tier_label(high, tier_map)} 先于 {_tier_label(low, tier_map)}",
            module="M4",
            source_xmind="§4 优先级",
            ini_override={"MirrorPriority": {str(high): "3", str(low): "1"}},
            actors=_assign_actors(
                {passive: 2, high: 1, low: 1},
                stagger={passive: 10.0, high: 0.0, low: 0.0},
            ),
            expect=CaseExpect(
                outcome="mirror_matched",
                priority_room_first=high,
            ),
            tags=["priority"],
        )
    )
    seq += 1

    cases.append(
        MirrorCase(
            case_id=f"m4_{seq:03d}",
            title="四房同匹 不应镜像",
            module="M4",
            source_xmind="§4 四房间",
            actors=_assign_actors({passive: 1, low: 1, high: 1, sorted_req[-1] if len(sorted_req) > 2 else high: 1}),
            expect=CaseExpect(outcome="no_mirror"),
            tags=["priority", "negative"],
            automation="semi",
        )
    )

    return cases


def generate_all_cases(
    cfg: MirrorRobotConfig,
    tier_map: Dict[int, str],
    modules: Optional[List[str]] = None,
) -> List[MirrorCase]:
    modules = modules or ["M1", "M2", "M3", "M4"]
    out: List[MirrorCase] = []
    if "M1" in modules:
        out.extend(generate_m1_cases(cfg, tier_map))
    if "M2" in modules:
        out.extend(generate_m2_cases(cfg, tier_map))
    if "M3" in modules:
        out.extend(generate_m3_cases(cfg, tier_map))
    if "M4" in modules:
        out.extend(generate_m4_cases(cfg, tier_map))
    return out
