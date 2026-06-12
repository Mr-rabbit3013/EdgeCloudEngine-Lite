from __future__ import annotations

from typing import Any, Dict, List

_LAUNCHER_ACTIVITY_MARKERS = (
    "launcher",
    "launcher3",
    "nexuslauncher",
    "lawnchair",
    "mui.home",
)
_GAME_ACTIVITY_MARKERS = (
    "gamecenter",
    "hallhome",
    "splashactivity",
    "splash",
    "platformcreator",
)
_MODE_SCREEN_EXTRA_MARKERS = ("快速开始", "南宁麻将", "底:1", "底：1", "银子场")
_TONGCHENG_HALL_MARKERS = ("浙江同城游", "经典棋牌", "同城棋牌", "新游抢鲜")
_DESKTOP_OCR_MARKERS = ("Appium Settings", "浏览器", "微信", "支付宝")


def is_launcher_activity(activity: str) -> bool:
    if not activity:
        return False
    normalized = activity.strip().lower()
    return any(marker in normalized for marker in _LAUNCHER_ACTIVITY_MARKERS)


def is_game_activity(activity: str, app_package: str) -> bool:
    if not activity:
        return False
    normalized = activity.strip().lower()
    if is_launcher_activity(activity):
        return False
    package = app_package.strip().lower()
    if package and package in normalized:
        return True
    if any(marker in normalized for marker in _GAME_ACTIVITY_MARKERS):
        return True
    if normalized.startswith(".ui."):
        return True
    return False


def _joined_text(results: List[Dict[str, Any]]) -> str:
    return "\n".join(str(item.get("text", "")) for item in results)


def screen_contains_any_text(results: List[Dict[str, Any]], keywords: List[str]) -> bool:
    joined = _joined_text(results)
    return any(keyword in joined for keyword in keywords if keyword)


def is_tongcheng_hall_screen(results: List[Dict[str, Any]]) -> bool:
    joined = _joined_text(results)
    if "浙江同城游" in joined:
        return True
    hall_hits = sum(1 for marker in _TONGCHENG_HALL_MARKERS if marker in joined)
    return hall_hits >= 2


def is_android_desktop_screen(
    results: List[Dict[str, Any]],
    activity: str = "",
    mode_names: List[str] | None = None,
) -> bool:
    if mode_names and is_mode_name_visible(results, mode_names):
        return False
    if screen_contains_any_text(results, list(_MODE_SCREEN_EXTRA_MARKERS)):
        return False
    if is_tongcheng_hall_screen(results):
        return False
    if activity and is_launcher_activity(activity):
        return True
    joined = _joined_text(results)
    if "同城游" in joined and ("游戏中心" in joined or "Appium Settings" in joined):
        return True
    if "Appium Settings" in joined and any(marker in joined for marker in _DESKTOP_OCR_MARKERS[1:]):
        return True
    return False


def is_mode_name_visible(results: List[Dict[str, Any]], mode_names: List[str]) -> bool:
    return screen_contains_any_text(results, mode_names)


def is_mode_selection_screen(results: List[Dict[str, Any]], mode_names: List[str]) -> bool:
    if is_mode_name_visible(results, mode_names):
        return True
    if screen_contains_any_text(results, list(_MODE_SCREEN_EXTRA_MARKERS)):
        return True
    joined = _joined_text(results)
    for name in mode_names:
        if len(name) >= 2 and name[:2] in joined:
            return True
    return False


def can_mark_mode_screen_ready(results: List[Dict[str, Any]], mode_names: List[str]) -> bool:
    """同步就绪必须 OCR 看到具体模式名，避免桌面/大厅误判。"""
    return is_mode_name_visible(results, mode_names)


def is_home_screen(
    results: List[Dict[str, Any]],
    activity: str = "",
    mode_names: List[str] | None = None,
) -> bool:
    return is_android_desktop_screen(results, activity, mode_names)
