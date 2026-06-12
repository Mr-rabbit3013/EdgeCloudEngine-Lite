from __future__ import annotations

import logging
import re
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


def capture_screen_png() -> Path:
    from auto_engine_client.api.appium.automator import snapshot

    tmp = Path(tempfile.mkstemp(suffix=".png")[1])
    snapshot(str(tmp))
    return tmp


def click_text_on_screen(keyword: str) -> bool:
    from auto_engine_client.api.appium.automator import click

    png = capture_screen_png()
    try:
        center = find_text_center(ocr_image(png), keyword)
        if not center:
            return False
        click(center[0], center[1])
        return True
    finally:
        try:
            png.unlink(missing_ok=True)
        except OSError:
            pass
