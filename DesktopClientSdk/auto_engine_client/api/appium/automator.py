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

from auto_engine_client.drivers.appium_impl import EngineAppiumClient


engine_appium = EngineAppiumClient()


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

