from __future__ import annotations

from typing import Dict, Tuple

# 900x1600 参考分辨率下的模式卡片点击比例（左/中）
MODE_CARD_RATIOS: Dict[str, Tuple[float, float]] = {
    "仙人山": (0.17, 0.72),
    "响水滩": (0.50, 0.72),
}


def resolve_mode_click_point(mode_name: str, width: int, height: int) -> Tuple[int, int]:
    ratio = MODE_CARD_RATIOS.get(mode_name)
    if ratio is None:
        raise KeyError(f"未配置模式坐标: {mode_name}")
    x = max(1, min(width - 1, int(width * ratio[0])))
    y = max(1, min(height - 1, int(height * ratio[1])))
    return x, y
