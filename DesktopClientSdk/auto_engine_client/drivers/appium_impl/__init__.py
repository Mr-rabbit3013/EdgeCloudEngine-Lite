# -*- coding:utf-8 -*-
# Time:2026/3/12
# Author:自动生成
# FileName:__init__.py
# SoftWare:PyCharm
"""
App 端（手机）自动化驱动入口。

使用方式示例：

    from auto_engine_client.drivers.appium_impl import EngineAppiumClient

该模块内部复用 webdriver_impl 下的 Appium 实现，
对外暴露统一的 EngineAppiumClient 类型，便于和 EngineWebdriverClient 并行使用。
"""
from auto_engine_client.drivers.appium_impl.appium_impl import EngineAppiumClient

