"""微信视频号直播 UI 配置。

由于视频号不支持 XPath 自动化，所有交互均通过坐标点击实现。
坐标在基准点上叠加可配置的随机偏移，模拟真实用户点击行为。
"""

from __future__ import annotations

import random
from dataclasses import dataclass, field
from typing import Any, Optional, Tuple

try:
    from appium.webdriver.webdriver import WebDriver
except ImportError:  # pragma: no cover - 仅 RPA 真机环境需要 Appium-Python-Client
    WebDriver = Any  # type: ignore[misc,assignment]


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
    # "发现"Tab 坐标（底部导航栏）
    # 示例：iPhone 14 Pro Max 尺寸 (1290x2796)
    discover_coordinate: Optional[Tuple[int, int]] = (753, 2546)

    # "视频号"入口坐标（发现页中）；未配置则 ``open_video_channel_from_discover`` 第二步失败
    video_channel_coordinate: Optional[Tuple[int, int]] = None

    # ==================== 发现页坐标 ====================
    # "视频号"入口坐标（发现页中）
    # 示例：在"发现"页中查找"视频号"图标

    # ==================== 视频号内页坐标 ====================
    # 内页"直播"Tab 坐标（视频号内页顶部导航）
    # 示例：(524, 728) - 视频号内页顶部的"直播"标签
    live_tab_coordinate: Optional[Tuple[int, int]] = (524, 728)

    # 直播间卡片坐标（视频号主页）
    # live_room_card_coordinate: Optional[Tuple[int, int]] = None

    live_tab_search: Optional[Tuple[int, int]] = (998, 204)

    live_tab_search_button: Optional[Tuple[int, int]] = (1115, 341)

    live_tab_search_text: Optional[Tuple[int, int]] = (1064, 214)

    # live_room_card_coordinate: Optional[Tuple[int, int]] = (621, 1385)

    live_room_card_coordinate: Optional[Tuple[int, int]] = (605, 838)

    live_room_outside_coordinate: Optional[Tuple[int, int]] = (1108, 242)


    live_cancel_ads: Optional[Tuple[int, int]] = (952, 2266)

    live_chat_button: Optional[Tuple[int, int]] = (153, 2515)

    live_message_send: Optional[Tuple[int, int]] = (1084, 2469)

    # ==================== 控件定位（XPath/文案 hint，供 AppiumBehaviorAExecutor）====================
    live_like_text_or_desc: Optional[str] = None
    live_follow_text: Optional[str] = None
    share_panel_entry_desc: Optional[str] = None
    share_target_friend_name: Optional[str] = None
    live_comment_edit_hint: Optional[str] = None
    live_send_button_text: Optional[str] = None

    # ==================== 搜索坐标（可选） ====================
    # 搜索输入框坐标
    search_input_coordinate: Optional[Tuple[int, int]] = None

    # ==================== 坐标随机波动 ====================
    # 每次点击在基准 (x, y) 上叠加均匀随机偏移，偏移量 ∈ [-n, n]（像素）
    # 设为 0 表示该轴不叠加随机偏移
    coordinate_jitter_x_px: int = 5
    coordinate_jitter_y_px: int = 5

    # ==================== Appium 配置 ====================
    platform_version: str = "15"
    # 点击后的稳定等待时间（秒）
    appium_stabilize_sleep_sec: float = 3.0
    # 启动应用后的等待时间（秒）
    appium_after_start_app_sleep_first_sec: float = 3.0
    appium_after_start_app_sleep_end_sec: float = 5.0

    # ==================== 运行时状态 ====================
    driver: Optional[WebDriver] = field(default=None, repr=False)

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

