# -*- coding: utf-8 -*-
"""
UI 层采集：与 ``tests/android_remote_engine_mount_sample_test.py`` 一致调用
``get_display_width`` / ``get_display_height``、``dump``、``snapshot``，
便于从 XML 中查找 XPath（Android 上常为 //node[@text='...'] 等）与截图对照。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict

from wechat_channel_live.rpa.appium_bootstrap import ensure_desktop_sdk_on_path


def capture_screen_and_hierarchy(
    out_dir: Path,
    *,
    prefix: str = "wechat_channel_live",
    device_id: str = "",
) -> Dict[str, Any]:
    """
    写出 page source（.xml）与 .png，并写一小段 meta（含分辨率）。

    说明：Appium 导出控件树为 XML，可搜索 bounds、text、content-desc、
    resource-id；XPath 由业务根据该文件自行编写。
    """
    ensure_desktop_sdk_on_path()
    from auto_engine_client.api.appium.automator import dump, get_display_height, get_display_width, snapshot

    out_dir.mkdir(parents=True, exist_ok=True)
    xml_path = out_dir / f"{prefix}_page.xml"
    png_path = out_dir / f"{prefix}_screen.png"
    dump(str(xml_path))
    snapshot(str(png_path))
    try:
        w, h = get_display_width(), get_display_height()
    except Exception:
        w, h = 0, 0
    meta = {
        "display_width": w,
        "display_height": h,
        "dump_xml": str(xml_path),
        "snapshot_png": str(png_path),
        "device_id": device_id,
        "hint": "在 dump_xml 中搜索控件，将稳定片段填入 WeChatLiveUIConfig",
    }
    meta_path = out_dir / f"{prefix}_capture_meta.json"
    meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    return meta
