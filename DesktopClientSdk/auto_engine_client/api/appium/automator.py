#!/usr/bin/env python
# -*- coding: utf-8 -*-
# Time:2026/3/19
# Author:自动生成
# FileName:automator.py
# SoftWare:PyCharm
"""
Appium 自动化 API（与 api/web、api/app 的使用形态保持一致）。

说明：
- 这里维护一个轻量级的单例 EngineAppiumClient，便于脚本直接调用 close()；
- 初始化建议仍由业务侧显式调用 init_appium/init_webdriver；
  若未初始化就调用 close，会直接返回 False。
"""

from typing import Any, Dict

from auto_engine_client.api.by_selector import BySelector
from auto_engine_client.api.click_event_type import ClickEvent
from auto_engine_client.drivers.appium_impl import EngineAppiumClient

FIND_TIMEOUT = 5.0

engine_appium = EngineAppiumClient()


def init_webdriver() -> bool:
    return engine_appium.init_webdriver()


def init_appium(remote_url: str, desired_caps: Dict[str, Any]) -> bool:
    return engine_appium.init_appium(remote_url=remote_url, desired_caps=desired_caps)


def stop_webdriver() -> bool:
    return engine_appium.stop_webdriver()


def preload_engine(shell_cmd: str, args: str):
    return engine_appium.preload_webdriver_automator(shell_cmd, args)


def close(target: str = "") -> bool:
    """
    关闭 Appium 场景下的应用：
    - target 为空：关闭当前会话对应 app（由 caps 的 appPackage 推断）/ 或 quit session
    - target 非空：按 appPackage 关闭指定 app
    """
    return engine_appium.close(target)


def get_page() -> str:
    """
    获取当前 Appium 控制页面句柄信息：
    - 返回当前 Activity（栈顶）
    """
    return engine_appium.get_page()


def get_view_hierarchy() -> list[str]:
    """
    获取当前 Appium 会话下可切换页面集合（targetIds）。
    """
    return engine_appium.get_view_hierarchy()


def switch_view(target: str, ext_params: Any = None) -> bool:
    """
    Android 端切换 App（激活/启动应用）。

    - target：appPackage（或你们约定用于 start_app/activate_app 的应用标识）
    - ext_params 可选：
        - activity / app_args / args：作为 activity 传给 start_app
    """
    if ext_params is None:
        ext_params = {}
    app_args = ""
    if isinstance(ext_params, dict):
        app_args = (
            ext_params.get("app_args")
            or ext_params.get("args")
            or ext_params.get("activity")
            or ""
        )
    else:
        app_args = str(ext_params)
    return engine_appium.start_app(target, app_args)


def switchView(target: str, ext_params: Any = None) -> bool:
    return switch_view(target, ext_params)


def open_url(url: str) -> bool:
    return engine_appium.open_url(url)


def goto(url: str, timeout: int = 30000) -> None:
    return engine_appium.goto(url=url, timeout=timeout)


def click(x, y, times: int = 1, click_event: (ClickEvent, str) = ClickEvent.CLICK.value) -> bool:
    click_type = click_event
    if isinstance(click_event, ClickEvent):
        click_type = click_event.value
    return engine_appium.click_location(x=x, y=y, times=times, click_event=click_type)


def click_by_selector(
    selector: BySelector,
    times: int = 1,
    timeout: float = FIND_TIMEOUT,
    click_event: (ClickEvent, str) = ClickEvent.CLICK,
) -> bool:
    click_type = click_event
    if isinstance(click_event, ClickEvent):
        click_type = click_event.value
    return engine_appium.click(selector, times, timeout, click_type)


def touch(x, y, times: int = 1) -> bool:
    return engine_appium.touch_location(x, y, times)


def touch_by_selector(selector: BySelector, times: int = 1, timeout: float = FIND_TIMEOUT) -> bool:
    return engine_appium.touch(selector, times, timeout)


def text(selector: BySelector, text: str, timeout: float = FIND_TIMEOUT) -> bool:
    return engine_appium.text(selector, text, timeout)


def get_text(selector: BySelector, timeout: float = FIND_TIMEOUT):
    return engine_appium.get_text(selector, timeout)


def get_property(selector: BySelector, property_str: str, timeout: float = FIND_TIMEOUT):
    return engine_appium.get_property(selector, property_str, timeout)


def exists(selector: BySelector, timeout: float = FIND_TIMEOUT) -> bool:
    return engine_appium.exists(selector, timeout)


def wait(selector: BySelector, timeout: float = FIND_TIMEOUT) -> bool:
    return engine_appium.wait(selector, timeout)


def get_parents(selector: BySelector, timeout: float = FIND_TIMEOUT):
    return engine_appium.get_parents(selector, timeout)


def get_child(selector: BySelector, index: int, timeout: float = FIND_TIMEOUT):
    return engine_appium.get_child(selector, index, timeout)


def get_children_count(selector: BySelector, timeout: float = FIND_TIMEOUT):
    return engine_appium.get_children_count(selector, timeout)


def get_selector_count(selector: BySelector, timeout: float = FIND_TIMEOUT):
    return engine_appium.get_selector_count(selector, timeout)


def swipe(*args) -> bool:
    """
    与 web API 一致：
    - swipe((sx, sy, ex, ey), steps)
    - swipe(sx, sy, ex, ey, steps)
    """
    return engine_appium.swipe(*args)


def drag(*args) -> bool:
    """
    与 web API 一致：
    - drag((sx, sy, ex, ey), steps)
    - drag(sx, sy, ex, ey, steps)
    """
    return engine_appium.drag(*args)


def swipe_by_points(point_array, steps):
    return engine_appium.swipe_array(arrayPoints=point_array, steps=int(steps))


def drag_by_points(point_array, steps):
    return engine_appium.drag_array(arrayPoints=point_array, steps=int(steps))


def home() -> bool:
    return engine_appium.home()


def back() -> bool:
    return engine_appium.back()


def recent() -> bool:
    return engine_appium.recent()


def start_app(package_name: str, app_args: str) -> None:
    return engine_appium.start_app(package_name, app_args)


def snapshot(path: str = ""):
    if not path:
        path = "appium_snapshot.png"
    return engine_appium.snapshot(path)


def dump(path: str = "") -> str:
    return engine_appium.dump(path)


def dump_tree():
    return engine_appium.dump_tree()


def execute_shell_command(shell: str) -> bool:
    return engine_appium.execute_shell_command(shell)


def get_display_width() -> int:
    return engine_appium.get_display_width()


def get_display_height() -> int:
    return engine_appium.get_display_height()


def find_selector_by_ocr(by_text: str) -> str:
    return engine_appium.find_selector_by_ocr(by_text)


def send_keyboard(key_text: str):
    return engine_appium.send_keyboard(key_text)


def save_element_screenshot(selector: BySelector, save_path: str, timeout: float = FIND_TIMEOUT) -> bool:
    return engine_appium.save_element_screenshot(selector, save_path, timeout)

