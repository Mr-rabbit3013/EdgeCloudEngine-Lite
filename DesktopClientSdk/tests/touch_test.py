# -*- coding:utf-8 -*-
# Time:1/21/25 PM4:35
# Author:秋田
# FileName:touch_test.py
# SoftWare:PyCharm
import os
import psutil
import win32gui
import win32con
import win32process


def get_installed_apps():
    """
    模拟获取已安装应用列表的函数。
    返回一个包含应用信息的列表，每个元素是一个字典。
    """
    # 示例数据，实际实现需要根据系统环境动态获取
    return [
        {"Name": "Notepad", "StartCommand": "notepad.exe"},
        {"Name": "Chrome", "StartCommand": "chrome.exe"},
        {"Name": "Calculator", "StartCommand": "calc.exe"}
    ]


class AppManager:
    def __init__(self):
        self.current_app = None

    def is_process_running(self, process_name):
        """
        检查指定的进程是否正在运行。

        :param process_name: 进程名称（如 notepad.exe）
        :return: 如果进程正在运行，返回 True；否则返回 False
        """
        for proc in psutil.process_iter(['pid', 'name']):
            if proc.info['name'] == process_name:
                return True
        return False

    def kill_process_by_name(self, process_name):
        """
        根据进程名称终止进程。

        :param process_name: 进程名称（如 notepad.exe）
        """
        for proc in psutil.process_iter(['pid', 'name']):
            if proc.info['name'] == process_name:
                try:
                    proc.kill()
                    print(f"已终止进程: {process_name}")
                except Exception as e:
                    print(f"终止进程失败: {e}")

    def close_window_by_title(self, window_title):
        """
        根据窗口标题关闭窗口。

        :param window_title: 窗口标题
        """

        def enum_windows_callback(hwnd, _):
            if win32gui.IsWindowVisible(hwnd):
                title = win32gui.GetWindowText(hwnd)
                if window_title in title:
                    win32gui.PostMessage(hwnd, win32con.WM_CLOSE, 0, 0)
                    print(f"已关闭窗口: {title}")

        win32gui.EnumWindows(enum_windows_callback, None)

    def start_app(self, packageName, args):
        """
        启动应用程序并传递命令行参数。
        如果应用已启动，则先关闭窗口并重新启动。
        """
        apps = get_installed_apps()
        for app in apps:
            app_name = app['Name']
            if packageName in app_name:
                self.current_app = app_name
                start_command = app["StartCommand"]

                # 检查应用是否已启动
                if self.is_process_running(start_command):
                    print(f"检测到应用已启动: {start_command}")

                    # 尝试关闭窗口
                    self.close_window_by_title(app_name)

                    # 如果窗口未关闭，强制终止进程
                    if self.is_process_running(start_command):
                        self.kill_process_by_name(start_command)

                # 拼装完整的启动命令
                if isinstance(args, list):
                    start_cmd = f'"{start_command}" {" ".join(args)}'
                else:
                    start_cmd = f'"{start_command}" {args}'

                # 使用 os.system 启动应用
                try:
                    print(f"执行命令: {start_cmd}")
                    os.system(start_cmd)
                    return True
                except Exception as e:
                    print(f"启动失败: {e}")
                    return False
        return False


def touch(x, y):
    print(x)
    print(y)

touch((100,110))
