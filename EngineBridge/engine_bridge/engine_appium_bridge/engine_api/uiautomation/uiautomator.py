#!/usr/bin/env python
# -*- coding: utf-8 -*-
# Time:2026/3/17
# Author:自动生成
# @File: uiautomator.py

from typing import Tuple

from engine_core.engine_impl.bridge_client_core import remote_appium_func_decorator
from engine_bridge.engine_appium_bridge.engine_api.selector.by_selector import BySelector as BySelector

FIND_TIMEOUT = 5.0


@remote_appium_func_decorator()
def preload_engine(shell_cmd: str, args: str):
    return True


@remote_appium_func_decorator(tuple_fields=("x", "y"))
def click(pos: Tuple[int, int], times: int = 1, click_event: str = "left_click") -> bool:
    return True


@remote_appium_func_decorator()
def click_by_selector(selector: BySelector, times: int = 1, timeout: float = FIND_TIMEOUT, click_event: str = "left_click") -> bool:
    return True


@remote_appium_func_decorator(tuple_fields=("x", "y"))
def touch(pos: Tuple[int, int], times: int = 1) -> bool:
    return True


@remote_appium_func_decorator()
def touch_by_selector(selector: BySelector, times: int = 1, timeout: float = FIND_TIMEOUT) -> bool:
    return True


@remote_appium_func_decorator(tuple_fields=("x", "y"))
def hover(pos: Tuple[int, int]):
    return True


@remote_appium_func_decorator()
def hover_by_selector(selector: BySelector, timeout: float = FIND_TIMEOUT):
    return True


@remote_appium_func_decorator(tuple_fields=("startX", "startY", "endX", "endY"))
def swipe(pos: Tuple[int, int, int, int], steps: int) -> bool:
    return True


@remote_appium_func_decorator(tuple_fields=("startX", "startY", "endX", "endY"))
def drag(pos: Tuple[int, int, int, int], steps: int) -> bool:
    return True


@remote_appium_func_decorator()
def text(selector: BySelector, text: str, timeout: float = FIND_TIMEOUT) -> bool:
    return True


@remote_appium_func_decorator()
def get_text(selector: BySelector, timeout: float = FIND_TIMEOUT) -> str:
    return ""


@remote_appium_func_decorator()
def get_property(selector: BySelector, property: str, timeout: float = FIND_TIMEOUT) -> str:
    return ""


@remote_appium_func_decorator()
def exists(selector: BySelector, timeout: float = FIND_TIMEOUT) -> bool:
    return True


@remote_appium_func_decorator()
def wait(selector: BySelector, timeout: float = FIND_TIMEOUT) -> bool:
    return True


@remote_appium_func_decorator()
def get_parents(selector: BySelector):
    return []


@remote_appium_func_decorator()
def get_child(selector: BySelector, index: int):
    return None


@remote_appium_func_decorator()
def get_children_count(selector: BySelector) -> int:
    return 0


@remote_appium_func_decorator()
def get_selector_count(selector: BySelector) -> int:
    return 0


@remote_appium_func_decorator()
def home() -> None:
    return None


@remote_appium_func_decorator()
def back() -> None:
    return None


@remote_appium_func_decorator()
def recent() -> None:
    return None


@remote_appium_func_decorator()
def start_app(packageName: str, app_args: str = "") -> None:
    return None


@remote_appium_func_decorator()
def open_url(url: str) -> None:
    return None


@remote_appium_func_decorator()
def close(target: str = "") -> bool:
    """
    关闭 Appium 自动化目标：
    - target 为空：关闭当前会话 app
    - target 非空：按 appPackage 关闭指定 app
    """
    return True


@remote_appium_func_decorator()
def get_page() -> str:
    """
    获取当前 Appium 页面句柄信息。
    - 返回当前 Activity（栈顶）
    """
    return ""


@remote_appium_func_decorator()
def snapshot(path: str = "") -> str:
    return ""


@remote_appium_func_decorator()
def dump(path: str = "") -> str:
    return ""


@remote_appium_func_decorator()
def get_display_width() -> int:
    return 0


@remote_appium_func_decorator()
def get_display_height() -> int:
    return 0


@remote_appium_func_decorator()
def execute_shell_command(shell: str) -> bool:
    return True

