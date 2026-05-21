"""
启动streamable服务器
"""
from web_tool_server import engine_mcp_server


if __name__ == "__main__":
    engine_mcp_server.run(
        transport="streamable-http",  # 启动SSE服务器，一般默认是sse模式,通信协议
        # mount_path="/sse",  # 挂载路径，一般默认是/sse
        # message_path="/messages/",  # 消息路径，一般默认是/messages/
        # streamable_http_path="/mcp",  # 流式HTTP路径，一般默认是/mcp
        # json_response=False,  # 是否返回JSON响应，一般默认是False
        # stateless_http=False,  # 是否无状态HTTP，一般默认是False
        # warn_on_duplicate_resources=True,  # 是否警告重复资源，一般默认是True
        # warn_on_duplicate_tools=True,  # 是否警告重复工具，一般默认是True
        # warn_on_duplicate_prompts=True,  # 是否警告重复提示，一般默认是True
        # dependencies=(),  # 依赖，一般默认是()
        # lifespan=None,  # 生命周期，一般默认是None
        # auth=None,  # 认证，一般默认是None
        host="127.0.0.1",  # 主机，一般默认是127.0.0.1
        port=8000,  # 端口，一般默认是8000
        log_level="DEBUG",  # 日志级别，一般默认是INFO
        path="/streamable",  # 路径，一般默认是/sse
    )