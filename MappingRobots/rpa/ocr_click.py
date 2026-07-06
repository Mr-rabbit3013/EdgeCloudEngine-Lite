from __future__ import annotations

import logging
import time
from typing import Any, Dict, List, Optional, Tuple

from MappingRobots.core.models import OcrClickTarget
from MappingRobots.core.ocr_client import RemoteOcrClient, find_text_center

logger = logging.getLogger(__name__)


def resolve_click_point(
    target: OcrClickTarget,
    *,
    device_id: str,
    ocr_results: List[Dict[str, Any]],
    allow_ratio_fallback: bool = False,
) -> Tuple[int, int, str]:
    if target.text:
        center = find_text_center(ocr_results, target.text)
        if center:
            return center[0], center[1], "remote_ocr_text"

    if allow_ratio_fallback and target.click_point:
        return target.click_point[0], target.click_point[1], "click_point"

    if allow_ratio_fallback and target.click_ratio:
        from startup_verify.rpa.ocr_helper import get_device_display_size

        width, height = get_device_display_size(device_id)
        x = max(1, min(width - 1, int(width * target.click_ratio[0])))
        y = max(1, min(height - 1, int(height * target.click_ratio[1])))
        return x, y, "click_ratio_fallback"

    visible = ", ".join(str(x.get("text", "")) for x in ocr_results[:8])
    raise RuntimeError(f"OCR 未找到目标文字 {target.text!r}；可见: {visible}")


def click_target(
    target: Optional[OcrClickTarget],
    *,
    device_id: str,
    device_label: str = "",
    ocr_client: Optional[RemoteOcrClient] = None,
    skip_if_none: bool = True,
    retries: int = 3,
    poll_sec: float = 2.0,
    allow_ratio_fallback: bool = False,
) -> bool:
    """远程 OCR 识别文字并 adb 点击。无 target 且 skip_if_none 时跳过。"""
    if target is None:
        if skip_if_none:
            logger.info("[ocr_click][%s] 无点击目标，跳过", device_label or device_id)
            return True
        raise ValueError("点击目标为空")
    if not target.text:
        raise ValueError("大厅/进房必须配置 OCR 识别文字 text，不再使用固定坐标")

    if ocr_client is None:
        ocr_client = RemoteOcrClient().start()

    from startup_verify.rpa.ocr_helper import adb_tap

    label = device_label or device_id
    last_err = ""
    for attempt in range(1, retries + 1):
        try:
            results = ocr_client.ocr_device(device_id)
            if target.ocr_region:
                x1, y1, x2, y2 = target.ocr_region
                results = [
                    item
                    for item in results
                    if _center_in_region(item.get("rect", item.get("box")), x1, y1, x2, y2)
                ]
            x, y, via = resolve_click_point(
                target,
                device_id=device_id,
                ocr_results=results,
                allow_ratio_fallback=allow_ratio_fallback,
            )
            adb_tap(device_id, x, y)
            logger.info(
                "[ocr_click][%s] tap via=%s (%s,%s) text=%s attempt=%s",
                label,
                via,
                x,
                y,
                target.text,
                attempt,
            )
            time.sleep(poll_sec)
            return True
        except Exception as exc:
            last_err = str(exc)
            logger.warning("[ocr_click][%s] attempt=%s failed: %s", label, attempt, exc)
            time.sleep(poll_sec)

    raise RuntimeError(f"[{label}] OCR 点击失败: {target.text!r} ({last_err})")


def _center_in_region(rect: Any, x1: int, y1: int, x2: int, y2: int) -> bool:
    from MappingRobots.core.ocr_client import _rect_center

    if not rect:
        return False
    pt = _rect_center(rect)
    if not pt:
        return False
    cx, cy = pt
    return x1 <= cx <= x2 and y1 <= cy <= y2


def click_match_button(
    *,
    device_id: str,
    button_text: str = "快速开始",
    ocr_client: Optional[RemoteOcrClient] = None,
) -> None:
    target = OcrClickTarget(text=button_text)
    click_target(
        target,
        device_id=device_id,
        ocr_client=ocr_client,
        skip_if_none=False,
        allow_ratio_fallback=False,
    )
