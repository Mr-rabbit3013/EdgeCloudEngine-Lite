from __future__ import annotations

from typing import Any, Dict, List

_LAUNCHER_ACTIVITY_MARKERS = ("launcher", "launcher3", "nexuslauncher")
_GAME_ACTIVITY_MARKERS = (
    "gamecenter",
    "hallhome",
    "splashactivity",
    "splash",
)
_MODE_SCREEN_EXTRA_MARKERS = ("快速开始", "南宁麻将", "底:1", "底：1", "银子场")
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
    package = app_package.strip().lower()
    if package and package in normalized:
        return True
    if any(marker in normalized for marker in _GAME_ACTIVITY_MARKERS):
        return True
    if normalized.startswith(".ui.") or normalized.startswith("."):
        return True
    return not is_launcher_activity(activity)


def _joined_text(results: List[Dict[str, Any]]) -> str:
    return "\n".join(str(item.get("text", "")) for item in results)


def screen_contains_any_text(results: List[Dict[str, Any]], keywords: List[str]) -> bool:
    joined = _joined_text(results)
    return any(keyword in joined for keyword in keywords if keyword)


def is_mode_selection_screen(results: List[Dict[str, Any]], mode_names: List[str]) -> bool:
    if screen_contains_any_text(results, mode_names):
        return True
    if screen_contains_any_text(results, list(_MODE_SCREEN_EXTRA_MARKERS)):
        return True
    joined = _joined_text(results)
    for name in mode_names:
        if len(name) >= 2 and name[:2] in joined:
            return True
    return False


def is_home_screen(
    results: List[Dict[str, Any]],
    activity: str = "",
    mode_names: List[str] | None = None,
) -> bool:
    if mode_names and is_mode_selection_screen(results, mode_names):
        return False
    if screen_contains_any_text(results, list(_MODE_SCREEN_EXTRA_MARKERS)):
        return False
    if activity and is_launcher_activity(activity):
        return True
    joined = _joined_text(results)
    if "Appium Settings" not in joined:
        return False
    return any(marker in joined for marker in ("浏览器", "微信", "支付宝"))
