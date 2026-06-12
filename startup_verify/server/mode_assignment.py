from __future__ import annotations

import random
from typing import Dict, List


def assign_game_modes(device_ids: List[str], modes: List[str], *, seed: int | None = None) -> Dict[str, str]:
    """
    为每台设备随机分配游戏模式，并保证每种模式至少有一台设备进入。

    算法：
    1. 随机打乱设备顺序
    2. 前 len(modes) 台设备依次覆盖每种模式（保证至少各 1 台）
    3. 其余设备在 modes 中随机选择
    """
    if not device_ids:
        return {}
    if len(modes) < 2:
        raise ValueError("至少需要配置 2 种游戏模式")
    if len(device_ids) < len(modes):
        raise ValueError(
            f"设备数 {len(device_ids)} 少于模式数 {len(modes)}，无法保证每种模式至少一台设备"
        )

    rng = random.Random(seed)
    shuffled = list(device_ids)
    rng.shuffle(shuffled)

    assignment: Dict[str, str] = {}
    for index, mode in enumerate(modes):
        assignment[shuffled[index]] = mode
    for device_id in shuffled[len(modes) :]:
        assignment[device_id] = rng.choice(modes)
    return assignment


def summarize_mode_assignment(assignment: Dict[str, str]) -> Dict[str, int]:
    summary: Dict[str, int] = {}
    for mode in assignment.values():
        summary[mode] = summary.get(mode, 0) + 1
    return summary
