 # -*- coding:utf-8 -*-
 # Time:2026/3/12
 # Author:自动生成
# FileName:appium_taobao_test.py
# SoftWare:PyCharm
"""
Appium 设备测试用例：
1. 通过 ADB 连接本地 Android 设备（需已启动 Appium Server）
2. 启动移动浏览器打开淘宝首页

使用前准备：
- 启动 Appium Server，例如：
    appium --address 127.0.0.1 --port 4723
- 确保 adb 能识别到设备：adb devices
- 根据你的设备与浏览器类型，调整 desired_caps（下面给的是常见的 Chrome WebView 示例）
"""

import json

from auto_engine_client.drivers.appium_impl import EngineAppiumClient


def main():
     # 示例 desired capabilities，可根据实际设备调整
     desired_caps = {
         "platformName": "Android",
         "platformVersion": "11",          # 设备系统版本
         "deviceName": "Android Emulator", # 或具体设备 ID
         "automationName": "UiAutomator2",
         "browserName": "Chrome",          # 使用移动 Chrome 浏览器
         "chromedriverExecutableDir": "",  # 如有定制 chromedriver，可在此指定目录
         "newCommandTimeout": 300,
     }

     client = EngineAppiumClient()
     # 直接通过 init_appium 初始化（也可以通过设置环境变量后调用 init_webdriver）
     client.init_appium(
         remote_url="http://127.0.0.1:4723/wd/hub",
         desired_caps=desired_caps,
     )

     # 打开淘宝首页
     client.goto("https://www.taobao.com")

     # 简单校验：等待页面 title 元素存在（这里只是演示 exists 调用）
     # 实际可根据需要填写更精确的 BySelector 条件
     from auto_engine_client.api.by_selector import BySelector

     title_selector = BySelector()
     title_selector.mText = "淘宝"  # 假设标题中包含“淘宝”
     exists = client.exists(title_selector, timeout=10.0)
     print("淘宝页面是否打开成功:", exists)

     # 测试结束，关闭 driver
     client.stop_webdriver()


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        print("Appium 测试失败:", e)

