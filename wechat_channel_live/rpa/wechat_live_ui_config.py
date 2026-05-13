"""微信视频号直播 UI 配置。

由于视频号不支持 XPath 自动化，所有交互均通过坐标点击实现。
坐标支持随机偏移（±5 像素），模拟真实用户点击行为。
"""

from dataclasses import dataclass, field
from typing import Optional, Tuple

from appium.webdriver.webdriver import WebDriver


@dataclass
class WeChatLiveUIConfig:
    """微信视频号直播 UI 配置。

    由于视频号不支持 XPath 自动化，所有交互均通过坐标点击实现。
    坐标支持随机偏移（±5 像素），模拟真实用户点击行为。
    """

    # ==================== 微信基础配置 ====================
    wechat_package: str = "com.tencent.mm"
    main_launcher_activity: str = "com.tencent.mm.ui.LauncherUI"

    # ==================== 导航坐标（底部 Tab） ====================
    # "发现"Tab 坐标（底部导航栏）
    # 示例：iPhone 14 Pro Max 尺寸 (1290x2796)
    discover_coordinate: Optional[Tuple[int, int]] = (753, 2546)

    # ==================== 发现页坐标 ====================
    # "视频号"入口坐标（发现页中）
    # 示例：在"发现"页中查找"视频号"图标
    video_channel_coordinate: Optional[Tuple[int, int]] = None

    # ==================== 视频号内页坐标 ====================
    # 内页"直播"Tab 坐标（视频号内页顶部导航）
    # 示例：(524, 728) - 视频号内页顶部的"直播"标签
    live_tab_coordinate: Optional[Tuple[int, int]] = (524, 728)

    # 直播间卡片坐标（视频号主页）
    live_room_card_coordinate: Optional[Tuple[int, int]] = None

    # ==================== 搜索坐标（可选） ====================
    # 搜索输入框坐标
    search_input_coordinate: Optional[Tuple[int, int]] = None

    # ==================== Appium 配置 ====================
    platform_version: int = 15
    # 点击后的稳定等待时间（秒）
    appium_stabilize_sleep_sec: float = 3.0
    # 启动应用后的等待时间（秒）
    appium_after_start_app_sleep_sec: float = 2.0

    # ==================== 运行时状态 ====================
    driver: Optional[WebDriver] = field(default=None, repr=False)

    # ==================== 辅助方法 ====================
    def get_desired_caps(self) -> dict:
        """生成 Appium desired caps。"""
        caps: dict = {
            "platformName": "Android",
            "appium:automationName": "UiAutomator2",
            "appium:deviceName": "Android",
            "appium:appPackage": self.wechat_package,
            "appium:appActivity": self.main_launcher_activity,
            "appium:noReset": True,
            "appium:skipServerInstallation": True,
            "appium:unicodeKeyboard": True,
            "appium:resetKeyboard": True,
            "appium:settings[allowInvisibleElements]": True,
        }
        return caps

    def get_discover_coordinate(self) -> Optional[Tuple[int, int]]:
        """获取"发现"Tab 坐标。"""
        return self.discover_coordinate

    def get_video_channel_coordinate(self) -> Optional[Tuple[int, int]]:
        """获取"视频号"入口坐标。"""
        return self.video_channel_coordinate

    def get_live_tab_coordinate(self) -> Optional[Tuple[int, int]]:
        """获取"直播"Tab 坐标。"""
        return self.live_tab_coordinate

    def get_live_room_card_coordinate(self) -> Optional[Tuple[int, int]]:
        """获取直播间卡片坐标。"""
        return self.live_room_card_coordinate

    def get_search_input_coordinate(self) -> Optional[Tuple[int, int]]:
        """获取搜索输入框坐标。"""
        return self.search_input_coordinate
