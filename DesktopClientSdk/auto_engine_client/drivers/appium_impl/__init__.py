# -*- coding:utf-8 -*-
# Time:2026/3/12
# Author:自动生成
# FileName:__init__.py
# SoftWare:PyCharm
import json
import shutil
import subprocess
import time
import urllib.error
import urllib.request
from typing import Tuple

from auto_engine_client.cloud_engine_context import logger
from auto_engine_client.drivers._dispatch import _r, _g

_mod = _r(0x02)
EngineAppiumClient = _g(_mod, 'EngineApp' + 'iumClient')
load_android_sdk_env_from_project_config = _g(_mod, 'load_android_sdk' + '_env_from_project_config')


def _check_appium_cli() -> bool:
    return shutil.which("appium") is not None


def _run_appium_cmd(args: list, timeout: float = 15.0) -> Tuple[int, str]:
    try:
        result = subprocess.run(
            ["appium", *args],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            timeout=timeout,
        )
        return result.returncode, (result.stdout or "")
    except Exception as e:
        return 1, f"failed to run: appium {' '.join(args)}\n{e}"


def _check_uiautomator2_installed() -> Tuple[bool, str]:
    if not _check_appium_cli():
        return False, "appium CLI not found"

    for cmd in (["driver", "list", "--installed"], ["driver", "list"]):
        code, out = _run_appium_cmd(cmd)
        if code == 0:
            return ("uiautomator2" in out.lower()), out

    for cmd in (["plugin", "list"],):
        code, out = _run_appium_cmd(cmd)
        if code == 0:
            return ("uiautomator2" in out.lower()), out

    return False, out if isinstance(out, str) else "unknown error"


def _is_appium_server_alive(url: str, timeout: float = 3.0) -> bool:
    try:
        with urllib.request.urlopen(url, timeout=timeout) as resp:
            if resp.status != 200:
                return False
            try:
                data = json.loads(resp.read().decode("utf-8"))
            except Exception:
                return True
            return isinstance(data, dict)
    except urllib.error.URLError:
        return False
    except Exception:
        return False


def _start_appium_server(
    host: str = "127.0.0.1",
    port: int = 4723,
    base_path: str = "/",
) -> None:
    cmd = [
        "appium",
        "--address",
        host,
        "--port",
        str(port),
        "--base-path",
        base_path,
    ]
    logger.info(f"尝试启动本地 Appium Server: {' '.join(cmd)}")
    try:
        subprocess.Popen(
            cmd,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    except Exception as e:
        logger.error(f"启动 Appium Server 失败: {e}")


def ensure_appium_environment(
    host: str = "127.0.0.1",
    port: int = 4723,
    base_path: str = "/",
    auto_start_server: bool = True,
    check_plugin: bool = True,
    wait_seconds: float = 0.0,
) -> None:
    sdk_root = load_android_sdk_env_from_project_config()
    if sdk_root:
        logger.info("[Appium] 已从项目配置加载 Android SDK: %s", sdk_root)

    if not _check_appium_cli():
        raise RuntimeError(
            "未检测到 appium 命令行（Appium 2.x）。\n"
            "请先安装 Appium 2：\n"
            "  npm install -g appium\n"
            "安装完成后可通过命令行验证：\n"
            "  appium -v\n"
        )

    if check_plugin:
        installed, output = _check_uiautomator2_installed()
        if not installed:
            raise RuntimeError(
                "检测到 Appium 未安装 uiautomator2（通常为 Appium 2 的 driver）。\n"
                "请优先执行以下命令安装 driver（Appium 2.x）：\n"
                "  appium driver install uiautomator2\n"
                "安装完成后可通过以下命令校验：\n"
                "  appium driver list --installed\n"
                "\n"
                "如你的环境确实使用 plugin 机制，也可以尝试：\n"
                "  appium plugin install --plugins uiautomator2\n"
                "并用以下命令校验：\n"
                "  appium plugin list\n"
                f"当前输出为：\n{output}"
            )

    status_url = f"http://{host}:{port}{base_path.rstrip('/')}/status"
    if _is_appium_server_alive(status_url):
        logger.info(f"检测到 Appium Server 已在 {status_url} 监听。")
        return

    if not auto_start_server:
        raise RuntimeError(
            f"未检测到正在运行的 Appium Server（探测 URL: {status_url}）。\n"
            "请先在命令行手动启动，例如：\n"
            f"  appium --address {host} --port {port} --base-path {base_path}\n"
        )

    _start_appium_server(host=host, port=port, base_path=base_path)

    if not wait_seconds or wait_seconds <= 0:
        logger.info(
            f"已触发 Appium Server 启动（非阻塞），稍后可用 /status 校验: {status_url}"
        )
        return

    deadline = time.time() + max(wait_seconds, 0)
    while time.time() < deadline:
        if _is_appium_server_alive(status_url):
            logger.info(f"Appium Server 已成功在 {status_url} 启动。")
            return
        time.sleep(1.0)

    raise RuntimeError(
        f"尝试启动 Appium Server 后仍未检测到 {status_url} 存活。\n"
        "请检查终端中的 Appium 日志，或手动执行以下命令排查：\n"
        f"  appium --address {host} --port {port} --base-path {base_path}\n"
    )