 # -*- coding:utf-8 -*-
 # Time:2026/3/12
 # Author:自动生成
 # FileName:appium_impl.py
 # SoftWare:PyCharm
"""
Appium 版 WebDriver 设备实现。

设计目标：
- 对外暴露的接口形态尽量与 `EngineWebdriverClient` 一致，便于上层以同一类型进行注入与调用；
- 内部使用 Appium WebDriver（appium-python-client），适合移动端 Web / App 场景；
- 仅实现当前最常用的一批方法，其它方法按需扩展。

注意：
- 本实现依赖 `appium-python-client`，若未安装将在初始化时报错：
    pip install Appium-Python-Client
"""

import json
import os
import re
import threading
import time
from typing import Literal, Any, Dict, Optional, Pattern

from auto_engine_client.api.by_selector import BySelector
from auto_engine_client.cloud_engine_context import logger

try:
    from appium import webdriver as appium_webdriver  # type: ignore
except ImportError as e:  # pragma: no cover - 运行时缺依赖时提示
    print(e)
    appium_webdriver = None


class EngineAppiumClient(object):
    """
    Appium 设备客户端。

    - 接口风格参考 `EngineWebdriverClient`（click/text/exists/...）；
    - 但内部直接同步调用底层 driver，而非通过任务队列。
    """

    def __init__(self) -> None:
        if appium_webdriver is None:
            raise ImportError(
                "EngineAppiumClient 需要安装 appium-python-client，"
                "请先执行: pip install Appium-Python-Client"
            )
        self.driver: Optional[appium_webdriver.Remote] = None  # type: ignore[valid-type]
        self._lock = threading.RLock()

    # ---------- 生命周期 ----------
    def init_webdriver(self) -> bool:
        """
        与 EngineWebdriverClient 保持统一入口：
        - 从环境变量中读取 Appium Server 地址和 desired_caps；
        - 方便在不直接调用 init_appium 的情况下，通过统一接口初始化。

        环境变量：
        - AUTOENGINE_APPIUM_SERVER_URL    默认: http://127.0.0.1:4723/wd/hub
        - AUTOENGINE_APPIUM_CAPS_JSON     JSON 字符串形式的 desired capabilities
        """
        remote_url = os.environ.get("AUTOENGINE_APPIUM_SERVER_URL", "http://127.0.0.1:4723/wd/hub")
        caps_raw = os.environ.get("AUTOENGINE_APPIUM_CAPS_JSON", "{}")
        try:
            desired_caps = json.loads(caps_raw) if caps_raw else {}
        except Exception as e:
            logger.error("[Appium] 解析 AUTOENGINE_APPIUM_CAPS_JSON 失败: %s", e)
            desired_caps = {}
        return self.init_appium(remote_url=remote_url, desired_caps=desired_caps)

    def init_appium(self, remote_url: str, desired_caps: Dict[str, Any]) -> bool:
        """
        初始化 Appium driver。

        :param remote_url: Appium Server 地址，如 http://127.0.0.1:4723/wd/hub
        :param desired_caps: Appium desired capabilities 字典
        """
        with self._lock:
            logger.info("[Appium] 初始化 driver, remote_url=%s", remote_url)
            self.driver = appium_webdriver.Remote(  # type: ignore[arg-type]
                command_executor=remote_url,
                desired_capabilities=desired_caps,
            )
            return True

    def preload_webdriver_automator(self, shell_cmd, args) -> bool:
        """
        为与 EngineWebdriverClient 保持接口一致而保留的占位方法。
        Appium 模式下通常不需要额外预加载逻辑，这里直接返回 True。
        """
        logger.info("[Appium] preload_webdriver_automator 占位实现，直接返回 True")
        return True

    def stop_webdriver(self) -> bool:
        """与 EngineWebdriverClient 保持接口名一致，用于释放资源。"""
        with self._lock:
            if self.driver is not None:
                logger.info("[Appium] 停止 driver")
                try:
                    self.driver.quit()
                finally:
                    self.driver = None
        return True

    # ---------- 基础导航 ----------
    def goto(self, url: str, timeout: int = 30000) -> None:
        """
        打开指定 URL。
        对于移动 Web，可通过浏览器上下文打开；对于原生 App，可忽略此调用。
        """
        with self._lock:
            if not self.driver:
                raise RuntimeError("Appium driver 尚未初始化，请先调用 init_appium")
            logger.info("[Appium] 打开 URL: %s", url)
            try:
                self.driver.get(url)
            except Exception as e:
                logger.error("[Appium] 打开 URL 失败: %s", e)
                raise

    # ---------- 点击 / 触控 ----------
    def click(self, selector, times: int, timeout: float, click_event) -> bool:
        """
        与 EngineWebdriverClient 接口保持一致：
        - selector: 可以是坐标元组 (x, y) 或 BySelector。
        - click_event: 当前实现不区分单击/双击，仅做单击。
        """
        with self._lock:
            if not self.driver:
                raise RuntimeError("Appium driver 尚未初始化")

            for _ in range(times):
                if isinstance(selector, tuple) and len(selector) >= 2:
                    x, y = selector[0], selector[1]
                    self.driver.tap([(x, y)])
                elif isinstance(selector, BySelector):
                    elem = self._find_element_by_selector(selector, timeout)
                    if elem is None:
                        return False
                    elem.click()
                else:
                    return False
        return True

    def click_location(self, x: int, y: int, times: int, click_event) -> bool:
        with self._lock:
            if not self.driver:
                raise RuntimeError("Appium driver 尚未初始化")
            for _ in range(times):
                self.driver.tap([(x, y)])
        return True

    def touch(self, selector, times: int, timeout: float) -> bool:
        """触控语义与 click 基本一致，这里直接复用 click 实现。"""
        return self.click(selector, times, timeout, click_event=None)

    def touch_location(self, x: int, y: int, times: int) -> bool:
        return self.click_location(x, y, times, click_event=None)

    # ---------- 文本输入 ----------
    def text(self, selector, text: str, timeout: float) -> bool:
        with self._lock:
            if not self.driver:
                raise RuntimeError("Appium driver 尚未初始化")

            if isinstance(selector, tuple) and len(selector) >= 2:
                x, y = selector[0], selector[1]
                self.driver.tap([(x, y)])
                self.driver.execute_script("mobile: type", {"text": text})
                return True
            elif isinstance(selector, BySelector):
                elem = self._find_element_by_selector(selector, timeout)
                if elem is None:
                    return False
                elem.click()
                elem.clear()
                elem.send_keys(text)
                return True
        return False

    # ---------- 属性 / 文本 ----------
    def get_text(self, selector, timeout: float):
        with self._lock:
            elem = self._find_element_by_selector(selector, timeout)
            if elem is None:
                return False
            return elem.text

    def get_property(self, selector, property: str, timeout: float):
        with self._lock:
            elem = self._find_element_by_selector(selector, timeout)
            if elem is None:
                return False
            # Appium WebElement 使用 get_attribute 获取属性
            return elem.get_attribute(property)

    def exists(self, selector, timeout: float) -> bool:
        with self._lock:
            elem = self._find_element_by_selector(selector, timeout)
            return elem is not None

    # ---------- 手势 ----------
    def swipe_location(self, start_x: int, start_y: int, end_x: int, end_y: int, steps: int) -> bool:
        with self._lock:
            if not self.driver:
                raise RuntimeError("Appium driver 尚未初始化")
            # 使用 TouchAction / W3C Actions，这里使用简化的 swipe
            try:
                self.driver.swipe(start_x, start_y, end_x, end_y, steps)
                return True
            except Exception as e:
                logger.error("[Appium] swipe_location 失败: %s", e)
                return False

    def drag_location(self, start_x: int, start_y: int, end_x: int, end_y: int, steps: int) -> bool:
        # 在大多数场景下，drag 与 swipe 行为类似
        return self.swipe_location(start_x, start_y, end_x, end_y, steps)

    def swipe_array(self, arrayPoints, steps: int) -> bool:
        """
        与 EngineWebdriverClient 接口对齐：按点阵执行一系列滑动。
        简单实现为依次对相邻点调用 swipe_location。
        """
        if not isinstance(arrayPoints, (list, tuple)) or len(arrayPoints) < 2:
            return False
        ok = True
        for i in range(len(arrayPoints) - 1):
            (sx, sy), (ex, ey) = arrayPoints[i], arrayPoints[i + 1]
            if not self.swipe_location(sx, sy, ex, ey, steps):
                ok = False
        return ok

    def drag_array(self, arrayPoints, steps: int) -> bool:
        """参考 swipe_array 实现 drag_array，保持接口一致。"""
        return self.swipe_array(arrayPoints, steps)

    # ---------- 等待 / 计数 ----------
    def wait(self, selector, timeout: float) -> bool:
        """
        与 EngineWebdriverClient.wait 行为保持一致：在超时时间内轮询 exists。
        """
        end = time.time() + timeout
        while time.time() < end:
            if self.exists(selector, timeout=1.0):
                return True
            time.sleep(0.2)
        return False

    def get_selector_count(self, selector: BySelector, timeout: float) -> int:
        """
        简化实现：若能找到元素则返回 1，否则 0。
        如需更精确统计，可按业务需要扩展为 find_elements。
        """
        elem = self._find_element_by_selector(selector, timeout)
        return 1 if elem is not None else 0

    # ---------- 浏览器 / 设备控制 ----------
    def open_url(self, url: str) -> bool:
        """
        为了兼容 EngineWebdriverClient.open_url，内部直接调用 goto。
        """
        self.goto(url)
        return True

    def back(self) -> bool:
        with self._lock:
            if not self.driver:
                raise RuntimeError("Appium driver 尚未初始化")
            try:
                self.driver.back()
                return True
            except Exception as e:
                logger.error("[Appium] back 失败: %s", e)
                return False

    def home(self) -> bool:
        """
        Appium 下 home 行为与平台相关，这里暂不做强实现，仅记录日志。
        上层如有需要，可通过 driver.execute_script 扩展。
        """
        logger.warning("[Appium] home 占位实现，未执行实际 Home 操作")
        return True

    def recent(self) -> bool:
        logger.warning("[Appium] recent 占位实现，未执行实际多任务操作")
        return True

    def snapshot(self, path: str) -> bool:
        with self._lock:
            if not self.driver:
                raise RuntimeError("Appium driver 尚未初始化")
            try:
                self.driver.get_screenshot_as_file(path)
                return True
            except Exception as e:
                logger.error("[Appium] snapshot 失败: %s", e)
                return False

    # ---------- 屏幕信息 ----------
    def get_display_width(self) -> int:
        with self._lock:
            if not self.driver:
                raise RuntimeError("Appium driver 尚未初始化")
            size = self.driver.get_window_size()
            return int(size.get("width", 0))

    def get_display_height(self) -> int:
        with self._lock:
            if not self.driver:
                raise RuntimeError("Appium driver 尚未初始化")
            size = self.driver.get_window_size()
            return int(size.get("height", 0))

    # ---------- 内部工具 ----------
    def _find_element_by_selector(self, selector: BySelector, timeout: float):
        """
        将 BySelector 映射为适合 Appium 的定位方式，并在超时时间内多维度查找元素。

        优先级大致为：
        1. xpath / mXpath
        2. 资源 id（mRes）
        3. 文本（mText，支持精确与正则）
        4. content-desc（mDesc，支持精确与正则）
        """
        if not self.driver:
            return None

        # 从 BySelector 中提取常用字段（与 playwright_impl 中使用的 mXxx 命名保持一致）
        data = selector.__dict__
        m_index = data.get("mIndex") or data.get("index")
        m_xpath = data.get("mXpath") or data.get("xpath")
        m_res = data.get("mRes") or data.get("res")
        m_text = data.get("mText") or data.get("text")
        m_desc = data.get("mDesc") or data.get("desc") or data.get("contentDescription")
        m_clazz = data.get("mClazz") or data.get("clazz") or data.get("className")

        end_time = time.time() + timeout
        last_error = None

        def _find_once():
            # 1. xpath 优先
            if isinstance(m_xpath, str) and m_xpath.strip():
                return self.driver.find_elements_by_xpath(m_xpath)  # type: ignore[attr-defined]

            # 2. 资源 id（Android）
            if isinstance(m_res, str) and m_res.strip():
                try:
                    # 通常 resource-id 形如 package:id/name；这里直接按 contains 匹配
                    return self.driver.find_elements_by_xpath(  # type: ignore[attr-defined]
                        f"//*[@resource-id='{m_res}' or contains(@resource-id, '{m_res}')]"
                    )
                except Exception:
                    pass

            # 3. 文本匹配
            if isinstance(m_text, str) and m_text.strip():
                return self.driver.find_elements_by_xpath(  # type: ignore[attr-defined]
                    f"//*[contains(@text, '{m_text}') or contains(., '{m_text}')]"
                )
            if isinstance(m_text, Pattern):
                # 使用 XPath 无法直接表达正则，这里做粗略匹配：先取所有有 text 的元素，再在 Python 侧过滤
                candidates = self.driver.find_elements_by_xpath("//*[@text or normalize-space(.)!='']")  # type: ignore[attr-defined]
                return [el for el in candidates if m_text.search(el.text or "")]  # type: ignore[union-attr]

            # 4. content-desc / accessibility id
            if isinstance(m_desc, str) and m_desc.strip():
                try:
                    return self.driver.find_elements_by_accessibility_id(m_desc)  # type: ignore[attr-defined]
                except Exception:
                    # 回退到 xpath 方式
                    return self.driver.find_elements_by_xpath(  # type: ignore[attr-defined]
                        f"//*[@content-desc='{m_desc}' or contains(@content-desc, '{m_desc}')]"
                    )
            if isinstance(m_desc, Pattern):
                candidates = self.driver.find_elements_by_xpath("//*[@content-desc]")  # type: ignore[attr-defined]
                return [el for el in candidates if m_desc.search(el.get_attribute("contentDescription") or "")]

            # 5. class name（clazz）
            if isinstance(m_clazz, str) and m_clazz.strip():
                try:
                    return self.driver.find_elements_by_class_name(m_clazz)  # type: ignore[attr-defined]
                except Exception:
                    return self.driver.find_elements_by_xpath(  # type: ignore[attr-defined]
                        f"//*[@class='{m_clazz}' or contains(@class, '{m_clazz}')]"
                    )

            return []

        while time.time() < end_time:
            try:
                elements = _find_once() or []
                if elements:
                    # 处理 index：与 EngineWebdriverClient 保持一致
                    if isinstance(m_index, int) and 0 <= m_index < len(elements):
                        return elements[m_index]
                    return elements[0]
            except Exception as e:
                last_error = e
            time.sleep(0.2)

        if last_error:
            logger.debug("[Appium] _find_element_by_selector 超时，最后一次错误: %s", last_error)
        return None

