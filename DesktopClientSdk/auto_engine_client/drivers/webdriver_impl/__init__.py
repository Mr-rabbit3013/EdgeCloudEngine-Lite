# -*- coding:utf-8 -*-
import os as _os
import platform as _platform
import subprocess as _subprocess
import glob as _glob
from playwright.sync_api import sync_playwright as _sync_playwright


def get_system_browser_path(browser_type):
    system = _platform.system().lower()
    if system == 'windows':
        base_path = _os.path.expanduser(f'~\\AppData\\Local\\ms-playwright')
        pattern = f"{browser_type}"
        for item in _os.listdir(base_path):
            if item.startswith(pattern):
                return _os.path.join(base_path, item)
    elif system == 'darwin':
        pattern = _os.path.expanduser(f'~/Library/Caches/ms-playwright/{browser_type}-*')
        paths = _glob.glob(pattern)
        return paths[0] if paths else None
    elif system == 'linux':
        pattern = _os.path.expanduser(f'~/.cache/ms-playwright/{browser_type}-*')
        paths = _glob.glob(pattern)
        return paths[0] if paths else None
    else:
        raise NotImplementedError(f"Unsupported platform: {system}")


def check_and_install_browser(browser_type):
    browser_path = get_system_browser_path(browser_type)
    if not browser_path:
        print(f"{browser_type.capitalize()} not found in system path. Installing...")
        try:
            _subprocess.run(['playwright', 'install', browser_type], check=True)
            print(f"{browser_type.capitalize()} installation completed.")
        except _subprocess.CalledProcessError as e:
            print(f"Failed to install {browser_type}: {e}")
    else:
        print(f"{browser_type.capitalize()} is already installed at {browser_path}.")


def ensure_playwright_browsers():
    browsers = ['chromium', 'firefox', 'webkit']
    for browser in browsers:
        check_and_install_browser(browser)


def get_browser_executable_paths():
    with _sync_playwright() as p:
        paths = {
            'chromium': p.chromium.executable_path if p.chromium else None,
            'firefox': p.firefox.executable_path if p.firefox else None,
            'webkit': p.webkit.executable_path if p.webkit else None
        }
    return paths


def init_browser():
    ensure_playwright_browsers()
    paths = get_browser_executable_paths()
    for browser, path in paths.items():
        if path:
            print(f"{browser.capitalize()} executable path: {path}")
        else:
            print(f"{browser.capitalize()} executable path not found.")


if __name__ == "__main__":
    init_browser()