from appium import webdriver
from appium.options.android import UiAutomator2Options

options = UiAutomator2Options()
options.platform_name = "Android"
options.automation_name = "UiAutomator2"
options.device_name = "ADDK6R4B25004242"   # 改成你实际的设备ID
options.app_package = "com.tencent.mm"
options.app_activity = ".ui.LauncherUI"
options.no_reset = True

driver = webdriver.Remote(
    command_executor="http://127.0.0.1:4723",
    options=options
)

print(f"Session 创建成功，ID: {driver.session_id}")

# 保持脚本运行，不要退出，直到你结束 Inspector 查看
input("按 Enter 键退出并关闭 Session...")
driver.quit()