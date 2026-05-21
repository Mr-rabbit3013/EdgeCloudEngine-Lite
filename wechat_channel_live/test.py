# -*- coding: utf-8 -*-
"""本地 Appium 调试脚本；设备 ID 从 scheduling_config.json 读取。"""

import logging

from appium import webdriver
from appium.options.android import UiAutomator2Options

from wechat_channel_live.log_setup import setup_logging
from wechat_channel_live.scheduling_config import load_scheduling_config, require_devices

setup_logging()
logger = logging.getLogger(__name__)

cfg = load_scheduling_config()
device_id = require_devices(cfg)[0].device_id

options = UiAutomator2Options()
options.platform_name = "Android"
options.automation_name = "UiAutomator2"
options.device_name = device_id
options.app_package = "com.tencent.mm"
options.app_activity = ".ui.LauncherUI"
options.no_reset = True

driver = webdriver.Remote(
    command_executor="http://127.0.0.1:4723",
    options=options,
)

logger.info("Session 创建成功，设备=%s，ID: %s", device_id, driver.session_id)

input("按 Enter 键退出并关闭 Session...")
driver.quit()
