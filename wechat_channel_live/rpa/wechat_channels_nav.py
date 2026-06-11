"""微信视频号导航器。

通过坐标点击实现微信视频号导航流程：
1. 点击"发现"Tab → 进入发现页
2. 点击"视频号"入口 → 进入视频号主页
3. 点击"直播"Tab → 进入直播间列表

所有坐标点击均带可配置的随机偏移（见 ``WeChatLiveUIConfig.coordinate_jitter_*_px``）。
"""

import logging
import random
import time
from typing import Any, Optional, Tuple

try:
    from appium.webdriver.webdriver import WebDriver
except ImportError:  # pragma: no cover
    WebDriver = Any  # type: ignore[misc,assignment]

from wechat_channel_live.rpa.wechat_live_ui_config import WeChatLiveUIConfig

logger = logging.getLogger(__name__)


class WeChatChannelsNav:
    """微信视频号导航器。

    通过坐标点击实现视频号导航，不依赖 XPath。
    """

    def __init__(self, ui: WeChatLiveUIConfig, driver: Optional[WebDriver] = None) -> None:
        """初始化导航器。

        Args:
            ui: UI 配置对象
            driver: WebDriver 实例。如果为 None，则从 ui 获取
        """
        self.ui = ui
        self.driver = driver if driver is not None else ui.driver

    # ==================== 底层点击方法 ====================

    def _tap_by_coordinate(self, x: int, y: int, label: str = "") -> bool:
        """通过坐标点击元素（视频号不支持 XPath，使用坐标点击）。

        Args:
            x: X 坐标
            y: Y 坐标
            label: 元素标签（用于日志）

        Returns:
            True 表示点击成功，False 表示失败
        """
        if not self.driver:
            logger.warning("[Nav] 无 WebDriver，无法点击 %s (%s, %s)", label, x, y)
            return False

        try:
            actual_x, actual_y = self.ui.apply_coordinate_jitter(x, y)
            logger.debug("[Nav] 点击 %s: (%s, %s) → 实际 (%s, %s)", label, x, y, actual_x, actual_y)
            try:
                from auto_engine_client.api.appium.automator import click

                click(actual_x, actual_y)
            except ImportError:
                # Appium tap 需传入坐标列表，而非两个独立 int
                self.driver.tap([(actual_x, actual_y)])

            time.sleep(0.5)
            return True
        except Exception as e:
            logger.warning("[Nav] 点击 %s 失败: %s", label, e)
            return False

    def _wait_for_stabilize(self) -> None:
        """等待页面稳定。"""
        time.sleep(self.ui.appium_stabilize_sleep_sec)

    # ==================== 导航方法 ====================

    def _tap_discover_tab(self) -> bool:
        """点击微信底部"发现"Tab。

        使用 WeChatLiveUIConfig 中配置的 discover_coordinate。

        Returns:
            True 表示点击成功，False 表示失败
        """
        coord = self.ui.get_discover_coordinate()
        if not coord:
            logger.warning("[Nav] discover_coordinate 未配置")
            return False

        return self._tap_by_coordinate(
            coord[0],
            coord[1],
            label="发现 Tab"
        )

    def _tap_video_channel_entry(self) -> bool:
        """点击"发现"页中的"视频号"入口。

        使用 WeChatLiveUIConfig 中配置的 video_channel_coordinate。

        Returns:
            True 表示点击成功，False 表示失败
        """
        coord = self.ui.get_video_channel_coordinate()
        if not coord:
            logger.warning("[Nav] video_channel_coordinate 未配置")
            return False

        return self._tap_by_coordinate(
            coord[0],
            coord[1],
            label="视频号入口"
        )

    def _tap_live_tab(self) -> bool:
        """点击视频号内页的"直播"Tab。

        使用 WeChatLiveUIConfig 中配置的 live_tab_coordinate。

        Returns:
            True 表示点击成功，False 表示失败
        """
        coord = self.ui.get_live_tab_coordinate()
        if not coord:
            logger.warning("[Nav] live_tab_coordinate 未配置")
            return False

        return self._tap_by_coordinate(
            coord[0],
            coord[1],
            label="直播 Tab"
        )

    # ==================== 公共导航流程 ====================

    def open_video_channel_from_discover(self) -> bool:
        """从"发现"页进入视频号。

        流程：
        1. 点击"发现"Tab → 等待页面加载
        2. 点击"视频号"入口 → 等待页面加载

        Returns:
            True 表示成功进入视频号，False 表示失败
        """
        # 步骤 1: 点击"发现"Tab
        # if not self._tap_discover_tab():
        #     print("[Nav] ❌ 点击发现Tab 失败")
        #     return False

        # 等待页面稳定
        self._wait_for_stabilize()

        # 步骤 2: 点击"视频号"入口
        if not self._tap_video_channel_entry():
            logger.warning("[Nav] 点击视频号入口失败")
            return False

        # 等待页面稳定
        self._wait_for_stabilize()
        return True

    def enter_live_tab(self) -> bool:
        """在视频号内页点击"直播"Tab。

        Returns:
            True 表示成功进入直播页面，False 表示失败
        """
        if not self._tap_live_tab():
            logger.warning("[Nav] 点击直播Tab 失败")
            return False

        # 等待页面稳定
        self._wait_for_stabilize()
        return True

    def goto_channels_live_default_path(self) -> bool:
        """使用默认路径进入视频号直播间列表。

        完整流程：
        1. 点击"发现"Tab
        2. 点击"视频号"入口
        3. 点击"直播"Tab

        Returns:
            True 表示成功进入直播间列表，False 表示失败
        """
        # 步骤 1: 进入视频号
        # if not self.open_video_channel_from_discover():
        #     print("[Nav] ❌ 进入视频号失败")
        #     return False

        # 步骤 2: 进入直播 Tab
        if not self.enter_live_tab():
            logger.warning("[Nav] 进入直播 Tab 失败")
            return False

        logger.info("[Nav] 成功进入视频号直播间列表")
        return True

    def launch_wechat_main(self) -> bool:
        """拉起微信主应用。

        Returns:
            True 表示成功启动微信，False 表示失败
        """
        if not self.driver:
            logger.warning("[Nav] 无 WebDriver")
            return False

        try:
            # 启动微信
            self.driver.start_activity(
                self.ui.wechat_package,
                self.ui.main_launcher_activity
            )

            # 等待应用启动（与 bootstrap 一致：区间内随机）
            time.sleep(
                random.uniform(
                    self.ui.appium_after_start_app_sleep_first_sec,
                    self.ui.appium_after_start_app_sleep_end_sec,
                )
            )
            logger.info("[Nav] 微信启动成功")
            return True
        except Exception as e:
            logger.warning("[Nav] 启动微信失败: %s", e)
            return False

    def try_open_channels_via_deep_link(self) -> bool:
        """尝试通过深链直接打开视频号。

        Returns:
            True 表示成功打开，False 表示失败（不支持深链）
        """
        # 当前不支持深链，返回 False 使用兜底路径
        logger.info("[Nav] 深链功能未启用，使用手动导航")
        return False

    def enter_live_list_and_open_card(self) -> bool:
        """在直播间列表中找到并点击直播间卡片。

        Returns:
            True 表示成功进入直播间，False 表示失败
        """
        coord = self.ui.get_live_room_card_coordinate()
        if coord:
            ok = self._tap_by_coordinate(
                coord[0],
                coord[1],
                label="直播间卡片",
            )
            if ok:
                from wechat_channel_live.timeline_daily import note_pool_enter

                note_pool_enter()
            return ok

        logger.warning("[Nav] live_room_card_coordinate 未配置，无法点击直播间卡片")
        return False

    def _tap_search_and_enter_room(self, room_id: str) -> bool:
        """在直播间列表/搜索中查找并进入指定直播间。

        Args:
            room_id: 直播间 ID 或搜索关键词

        Returns:
            True 表示成功进入直播间，False 表示失败
        """
        # 搜索进房见 appium_bootstrap.enter_live_room_from_search（live_tab_search* 坐标）
        logger.info("[Nav] [TODO] 搜索直播间: %s", room_id)
        return False
