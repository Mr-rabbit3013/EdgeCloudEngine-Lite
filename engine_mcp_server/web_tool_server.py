"""
工具服务器,这是一个MCP的服务端程序
"""
from fastmcp import FastMCP

from engine_api.selector.by import By
from engine_api.automator.uiautomation import *
from engine_core import finish_script, cloud_rpa_context, get_bounds_to_rects
from engine_core.app import async_main_with_websocket
from engine_core.client_devices_manager import client_device_manager

from engine_core.logger import logger
from settings import config

# 创建或初始化了一个 MCP 服务器实例
engine_mcp_server = FastMCP(name="自动化引擎工具服务器", instructions="这是一个自动化引擎工具服务器，用于调用EdgeCloudEngine")
# 初始化engine客户端连接
WS_URL = config.pick('engine_settings.WS_URL')  # 客户端连接地址（服务端在 0.0.0.0:8765 监听）
TARGET_ID = config.pick('engine_settings.TARGET_ID')  # 机器人目标 ID
async_main_with_websocket(targetId=TARGET_ID, ws_url=WS_URL, logger_switch=True, role='robot')


def switch_web_robot():
    robot_list = list(client_device_manager.engine_robot_clients.get(cloud_rpa_context.current_devices_id).keys())
    for robot_type in robot_list:
        if robot_type.endswith("webdriver"):
            client_device_manager.switch_engine_context_by_engine_id(robot_type)
            break

switch_web_robot()


@engine_mcp_server.tool(
    title="打开网页",  # 工具的标题，一般默认是函数名
    description="打开网页",  # 工具的描述，一般默认是函数文档字符串
)
def open_url(url: str) -> None:
    open_url(url)  # 调用engine的open_url函数打开目标网页

@engine_mcp_server.tool(
    title="关闭当前自动化目标",  # 工具的标题，一般默认是函数名
)
def close(target: str = "") -> bool:
    """
    关闭当前自动化目标。

    约定：
    - WebDriver: target 为空关闭浏览器；target 为 URL 时关闭对应 TAB；
    - Windows Automator: target 为空关闭前台应用；target 非空按应用/窗口名关闭；

    :param target: 关闭目标标识（URL / 应用名 / 包名），为空表示关闭当前默认目标。
    :return: 是否关闭成功。
    """
    return close(target)

@engine_mcp_server.tool(
    title="关闭当前自动化目标",  # 工具的标题，一般默认是函数名
)
def engine_By(target: str = "") -> bool:
    """
    关闭当前自动化目标。

    约定：
    - WebDriver: target 为空关闭浏览器；target 为 URL 时关闭对应 TAB；
    - Windows Automator: target 为空关闭前台应用；target 非空按应用/窗口名关闭；

    :param target: 关闭目标标识（URL / 应用名 / 包名），为空表示关闭当前默认目标。
    :return: 是否关闭成功。
    """
    return close(target)





@engine_mcp_server.tool(
    name="my_serarch_tool",  # 工具的名称，一般默认是函数名
    title="搜索工具",  # 工具的标题，一般默认是函数名
    description="搜索工具",  # 工具的描述，一般默认是函数文档字符串
    tags={"搜索"},  # 工具的标签，一般默认是函数名
    output_schema={
        "type": "object",  # 工具的输出结构，一般默认是object类型
        "properties": {
            "result": {"type": "string"},  # 工具的输出结构，一般默认是string类型
        },  # 工具的输出结构，一般默认是object类型
    },  # 工具的输出结构，一般默认是object类型
)
def my_serarch_tool(query: str) -> str:
    return f"搜索结果: {query}"  # 工具的返回值，一般默认是函数返回值



# 提示词模版
@engine_mcp_server.prompt(
    name="my_serarch_prompt_template",  # 提示词模版的名称，一般默认是函数名
    title="搜索提示词模版",  # 提示词模版的标题，一般默认是函数名
    description="搜索提示词模版",  # 提示词模版的描述，一般默认是函数文档字符串
    tags=["搜索"],  # 提示词模版的标签，一般默认是函数名
)
def my_serarch_prompt_template(query: str) -> str:
    return f"搜索提示词模版: {query}"  # 提示词模版的返回值，一般默认是函数返回值



# 结构化资源：自动序列化字典为JSON
@engine_mcp_server.resource("resource://config")
def my_serarch_resource() -> dict:
    return {
        "theme": "dark",
        "version": "1.0.0",
        "features": [
            "tools",
            "resources",
        ],
        "result": "搜索结构化资源:"
    }  # 结构化资源的返回值，一般默认是函数返回值
