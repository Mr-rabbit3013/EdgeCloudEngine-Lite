from __future__ import annotations

from typing import Dict, Tuple

# 900x1600 横屏模式选择页：卡片在屏幕中部，勿点到底部「快速开始」
MODE_CARD_RATIOS: Dict[str, Tuple[float, float]] = {
    "仙人山": (0.17, 0.45),
    "响水滩": (0.50, 0.45),
}


def resolve_mode_click_point(mode_name: str, width: int, height: int) -> Tuple[int, int]:
    ratio = MODE_CARD_RATIOS.get(mode_name)
    if ratio is None:
        raise KeyError(f"未配置模式坐标: {mode_name}")
    x = max(1, min(width - 1, int(width * ratio[0])))
    y = max(1, min(height - 1, int(height * ratio[1])))
    return x, y
