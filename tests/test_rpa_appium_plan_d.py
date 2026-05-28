# -*- coding: utf-8 -*-
"""方案 D：双 Appium 端口、会话 caps 与并发配置解析。"""

from __future__ import annotations

import unittest

from wechat_channel_live.scheduling_config import (
    DeviceConfig,
    RpaConcurrencyConfig,
    SchedulingConfig,
    build_rpa_concurrency_config,
    default_appium_session_caps,
    merge_appium_extra_caps,
    resolve_device_appium_port,
)


class RpaPlanDConfigTest(unittest.TestCase):
    def test_resolve_device_appium_port_dual_server(self) -> None:
        rpa = RpaConcurrencyConfig(dual_appium_server=True, appium_base_port=4723)
        d0 = DeviceConfig(device_id="dev0", account_ids=["a"])
        d1 = DeviceConfig(device_id="dev1", account_ids=["b"])
        self.assertEqual(resolve_device_appium_port(d0, 0, rpa, concurrent=True), 4723)
        self.assertEqual(resolve_device_appium_port(d1, 1, rpa, concurrent=True), 4724)

    def test_explicit_device_port_overrides_dual(self) -> None:
        rpa = RpaConcurrencyConfig(dual_appium_server=True, appium_base_port=4723)
        d = DeviceConfig(device_id="dev", account_ids=["a"], appium_port=5000)
        self.assertEqual(resolve_device_appium_port(d, 0, rpa, concurrent=True), 5000)

    def test_merge_appium_extra_caps_includes_session_defaults(self) -> None:
        rpa = build_rpa_concurrency_config(
            SchedulingConfig(
                rpa={
                    "appium_session_caps": {"settingsAppStartupTimeout": 45000},
                }
            )
        )
        device = DeviceConfig(device_id="d", account_ids=["a"], appium_caps={"newCommandTimeout": 90})
        merged = merge_appium_extra_caps(device, rpa)
        self.assertGreaterEqual(merged["uiautomator2ServerInstallTimeout"], 120000)
        self.assertEqual(merged["settingsAppStartupTimeout"], 45000)
        self.assertEqual(merged["newCommandTimeout"], 90)

    def test_default_appium_session_caps_keys(self) -> None:
        caps = default_appium_session_caps()
        self.assertIn("settingsAppStartupTimeout", caps)
        self.assertIn("adbSettingsAppLaunchTimeout", caps)


if __name__ == "__main__":
    unittest.main()
