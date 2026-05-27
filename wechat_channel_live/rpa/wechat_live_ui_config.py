"""微信视频号直播 UI 配置。

由于视频号不支持 XPath 自动化，所有交互均通过坐标点击实现。
坐标在基准点上叠加可配置的随机偏移，模拟真实用户点击行为。

坐标按 ``device_id`` 在 ``DEVICE_UI_COORDINATE_PRESETS`` 中分别维护；
``scheduling_config.json`` 里 ``devices[].wechat_ui`` 仍可覆盖单台设备的坐标。
"""

from __future__ import annotations

import random
from dataclasses import dataclass, field, replace
from typing import Any, Dict, Optional, Tuple

try:
    from appium.webdriver.webdriver import WebDriver
except ImportError:  # pragma: no cover - 仅 RPA 真机环境需要 Appium-Python-Client
    WebDriver = Any  # type: ignore[misc,assignment]


# 所有坐标类字段（含 *_coordinate 与其它命名）
UI_COORDINATE_FIELD_NAMES: Tuple[str, ...] = (
    "discover_coordinate",
    "video_channel_coordinate",
    "live_tab_coordinate",
    "live_tab_search",
    "live_tab_search_button",
    "live_tab_search_text",
    "live_room_card_coordinate",
    "live_room_outside_coordinate",
    "live_cancel_ads",
    "live_chat_button",
    "live_message_send",
    "search_input_coordinate",
)


def _scale_point(
    x: int,
    y: int,
    *,
    from_width: int,
    from_height: int,
    to_width: int,
    to_height: int,
) -> Tuple[int, int]:
    """按屏幕分辨率等比缩放坐标（供新设备初值估算）。"""
    return (
        round(x * to_width / from_width),
        round(y * to_height / from_height),
    )


# ADDK6R4B25004242 已在真机验证（1200×2652）
_ADDK6R4B25004242_COORDINATES: Dict[str, Optional[Tuple[int, int]]] = {
    "discover_coordinate": (753, 2546),
    "video_channel_coordinate": None,
    "live_tab_coordinate": (524, 728),
    "live_tab_search": (998, 204),
    "live_tab_search_button": (1115, 341),
    "live_tab_search_text": (1064, 214),
    "live_room_card_coordinate": (605, 838),
    "live_room_outside_coordinate": (1108, 242),
    "live_cancel_ads": (952, 2266),
    "live_chat_button": (153, 2515),
    "live_message_send": (1084, 2469),
    "search_input_coordinate": None,
}

# e4acfeba 分辨率 1080×2392；初值为 ADDK 坐标等比缩放，请按真机微调
_E4ACFEBA_COORDINATES: Dict[str, Optional[Tuple[int, int]]] = {
    key: (
        _scale_point(
            value[0],
            value[1],
            from_width=1200,
            from_height=2652,
            to_width=1080,
            to_height=2392,
        )
        if value is not None
        else None
    )
    for key, value in _ADDK6R4B25004242_COORDINATES.items()
}

DEVICE_UI_COORDINATE_PRESETS: Dict[str, Dict[str, Optional[Tuple[int, int]]]] = {
    "ADDK6R4B25004242": dict(_ADDK6R4B25004242_COORDINATES),
    "e4acfeba": dict(_E4ACFEBA_COORDINATES),
}


@dataclass
class WeChatLiveUIConfig:
    """微信视频号直播 UI 配置。

    由于视频号不支持 XPath 自动化，所有交互均通过坐标点击实现。
    坐标在基准点上叠加随机偏移，范围由 ``coordinate_jitter_*_px`` 配置。
    """

    # ==================== 微信基础配置 ====================
    wechat_package: str = "com.tencent.mm"
    main_launcher_activity: str = "com.tencent.mm.ui.LauncherUI"
    # 搜索进房关键词（仅 UI）；弹幕文案见 live_comment.resolve_live_comment
    live_room: str = ""

    # ==================== 导航坐标（底部 Tab） ====================
    discover_coordinate: Optional[Tuple[int, int]] = None
    video_channel_coordinate: Optional[Tuple[int, int]] = None

    # ==================== 视频号内页坐标 ====================
    live_tab_coordinate: Optional[Tuple[int, int]] = None
    live_tab_search: Optional[Tuple[int, int]] = None
    live_tab_search_button: Optional[Tuple[int, int]] = None
    live_tab_search_text: Optional[Tuple[int, int]] = None
    live_room_card_coordinate: Optional[Tuple[int, int]] = None
    live_room_outside_coordinate: Optional[Tuple[int, int]] = None
    live_cancel_ads: Optional[Tuple[int, int]] = None
    live_chat_button: Optional[Tuple[int, int]] = None
    live_message_send: Optional[Tuple[int, int]] = None

    # ==================== 控件定位（XPath/文案 hint，供 AppiumBehaviorAExecutor）====================
    live_like_text_or_desc: Optional[str] = None
    live_follow_text: Optional[str] = None
    share_panel_entry_desc: Optional[str] = None
    share_target_friend_name: Optional[str] = None
    live_comment_edit_hint: Optional[str] = None
    live_send_button_text: Optional[str] = None

    # ==================== 搜索坐标（可选） ====================
    search_input_coordinate: Optional[Tuple[int, int]] = None

    # ==================== 坐标随机波动 ====================
    coordinate_jitter_x_px: int = 5
    coordinate_jitter_y_px: int = 5

    # ==================== Appium 配置 ====================
    platform_version: str = "15"
    appium_stabilize_sleep_sec: float = 3.0
    appium_after_start_app_sleep_first_sec: float = 3.0
    appium_after_start_app_sleep_end_sec: float = 5.0

    # ==================== 运行时状态 ====================
    device_id: str = ""
    driver: Optional[WebDriver] = field(default=None, repr=False)

    @classmethod
    def for_device(cls, device_id: Optional[str] = None) -> "WeChatLiveUIConfig":
        """按 ``device_id`` 加载坐标预设；未知设备返回无坐标默认实例。"""
        ui = cls()
        did = (device_id or "").strip()
        if not did:
            return ui
        preset = DEVICE_UI_COORDINATE_PRESETS.get(did)
        if not preset:
            return replace(ui, device_id=did)
        overrides = {k: v for k, v in preset.items() if k in UI_COORDINATE_FIELD_NAMES}
        return replace(ui, device_id=did, **overrides)

    def apply_coordinate_jitter(self, x: int, y: int) -> Tuple[int, int]:
        """在基准坐标上叠加随机偏移，供坐标点击统一调用。"""
        jx = max(0, self.coordinate_jitter_x_px)
        jy = max(0, self.coordinate_jitter_y_px)
        ox = random.randint(-jx, jx) if jx else 0
        oy = random.randint(-jy, jy) if jy else 0
        return (x + ox, y + oy)

    def get_discover_coordinate(self) -> Optional[Tuple[int, int]]:
        return self.discover_coordinate

    def get_video_channel_coordinate(self) -> Optional[Tuple[int, int]]:
        return self.video_channel_coordinate

    def get_live_tab_coordinate(self) -> Optional[Tuple[int, int]]:
        return self.live_tab_coordinate

    def get_live_room_card_coordinate(self) -> Optional[Tuple[int, int]]:
        return self.live_room_card_coordinate

    def get_live_room_outside_coordinate(self) -> Optional[Tuple[int, int]]:
        return self.live_room_outside_coordinate
