from __future__ import annotations

import logging
import re
import subprocess
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

logger = logging.getLogger(__name__)


def ocr_image(image_path: str | Path) -> List[Dict[str, Any]]:
    from auto_engine_client.drivers.ocr_driver_impl import process_long_image_with_rapidocr

    results = process_long_image_with_rapidocr(str(image_path))
    return results if isinstance(results, list) else []


def _rect_center(rect: Any) -> Optional[Tuple[int, int]]:
    if isinstance(rect, dict):
        left = rect.get("left", rect.get("x", 0))
        top = rect.get("top", rect.get("y", 0))
        width = rect.get("width", rect.get("w", 0))
        height = rect.get("height", rect.get("h", 0))
    elif isinstance(rect, (list, tuple)) and len(rect) >= 4:
        left, top, width, height = rect[0], rect[1], rect[2], rect[3]
    else:
        return None
    return int(left + width / 2), int(top + height / 2)


def find_text_center(results: List[Dict[str, Any]], keyword: str) -> Optional[Tuple[int, int]]:
    if not keyword:
        return None
    pattern = re.compile(re.escape(keyword))
    for item in results:
        text = str(item.get("text", "")).strip()
        if not text or not pattern.search(text):
            continue
        center = _rect_center(item.get("rect"))
        if center:
            logger.info("[ocr] matched text=%s center=%s", text, center)
            return center
    return None


def screen_contains_any_text(results: List[Dict[str, Any]], keywords: List[str]) -> bool:
    joined = "\n".join(str(item.get("text", "")) for item in results)
    return any(keyword in joined for keyword in keywords if keyword)


def capture_device_png(device_id: str) -> Path:
    """按 device_id 走 adb 截屏，避免多设备时 Appium 截到别的模拟器画面。"""
    tmp = Path(tempfile.mkstemp(suffix=".png")[1])
    cmd = ["adb", "-s", device_id, "exec-out", "screencap", "-p"]
    result = subprocess.run(cmd, capture_output=True, timeout=30, check=False)
    if result.returncode != 0 or not result.stdout:
        raise RuntimeError(
            f"adb screencap failed device={device_id} rc={result.returncode} "
            f"err={(result.stderr or b'').decode('utf-8', errors='ignore')}"
        )
    tmp.write_bytes(result.stdout)
    return tmp


def capture_screen_png(device_id: str = "") -> Path:
    if device_id:
        return capture_device_png(device_id)
    from auto_engine_client.api.appium.automator import snapshot

    tmp = Path(tempfile.mkstemp(suffix=".png")[1])
    snapshot(str(tmp))
    return tmp


def get_device_display_size(device_id: str) -> Tuple[int, int]:
    result = subprocess.run(
        ["adb", "-s", device_id, "shell", "wm", "size"],
        capture_output=True,
        text=True,
        timeout=15,
        check=False,
    )
    text = (result.stdout or "").strip()
    match = re.search(r"Physical size:\s*(\d+)x(\d+)", text)
    if match:
        return int(match.group(1)), int(match.group(2))
    match = re.search(r"Override size:\s*(\d+)x(\d+)", text)
    if match:
        return int(match.group(1)), int(match.group(2))
    return 900, 1600


def adb_tap(device_id: str, x: int, y: int) -> None:
    subprocess.run(
        ["adb", "-s", device_id, "shell", "input", "tap", str(x), str(y)],
        capture_output=True,
        text=True,
        timeout=15,
        check=False,
    )


def click_text_on_screen(keyword: str, device_id: str = "") -> bool:
    from auto_engine_client.api.appium.automator import click

    png = capture_screen_png(device_id)
    try:
        center = find_text_center(ocr_image(png), keyword)
        if not center:
            return False
        if device_id:
            adb_tap(device_id, center[0], center[1])
        else:
            click(center[0], center[1])
        return True
    finally:
        try:
            png.unlink(missing_ok=True)
        except OSError:
            pass
