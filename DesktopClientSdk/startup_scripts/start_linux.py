# -*- coding:utf-8 -*-
# Time:3/31/25 AM10:05
# Author:秋田
# FileName:native_robot.py
# SoftWare:PyCharm
"""
原生机器人入口脚本
使用Token认证模式，从命令行参数获取 taskToken，然后通过接口获取实际配置
"""
import os
import sys
import argparse
import time
import threading
import requests

# 在导入 logger 之前先解析参数以设置加密选项
_parser = argparse.ArgumentParser(description='启动原生机器人', add_help=False)
_parser.add_argument('--log_encrypt', type=str, default='true', choices=['true', 'false'],
                     help='是否启用日志加密（默认: true）')
_pre_args, _ = _parser.parse_known_args()

# 设置日志加密开关（在导入 logger 之前）
from auto_engine_client.logger import _initialize_logger

_log_encrypt_enabled = _pre_args.log_encrypt.lower() == 'true'
_initialize_logger(encrypt_enabled=_log_encrypt_enabled)

# 现在可以安全导入其他模块
from auto_engine_client.communications.mqtt_comm_adapter import MqttCommunicationAdapter
from auto_engine_client.models.activity_robot_model import ActivityRobotModel

from auto_engine_client.clients.callback.iengine_remote_status_callback import EngineRemoteStatusCallback
from auto_engine_client.cloud_engine_config import CloudEngineConfig
from auto_engine_client.cloud_engine_context import CloudEngineContext, logger
from auto_engine_client.cloud_engine_core import CloudEngineCore
from auto_engine_client.listeners.robot_channel_status_listener import RobotConnectionStatusListener
from auto_engine_client.listeners.robot_task_status_listener import RpaTaskStatusCallback
from auto_engine_client.models.robot_client_model import RobotClientModel
from auto_engine_client.api.web.automator import open_url
from auto_engine_client.drivers.webdriver_impl.webdriver_impl import engine_webdriver

MSG_WATCH_DOG = 9100012
DEF_WATCH_DOG_MAX_TIME = 100000


class NativeRobotConfig(object):
    """原生机器人配置类（从接口返回的启动参数初始化）"""

    def __init__(self, **kwargs):
        # 基本信息
        self.robot_id = kwargs.get('robot_id')
        self.user_id = kwargs.get('user_id')
        self.user_client_id = kwargs.get('user_client_id')

        # 通信ID
        self.auto_mm_target_id = kwargs.get('auto_mm_target_id')
        self.robot_target_id = kwargs.get('robot_target_id')

        # MQTT配置
        self.access_key_id = kwargs.get('access_key_id')
        self.access_key_secret = kwargs.get('access_key_secret')
        self.bucket_name = kwargs.get('bucket_name')
        self.instance_id = kwargs.get('instance_id')
        self.oss_endpoint = kwargs.get('oss_endpoint')
        self.region_id = kwargs.get('region_id')
        self.rpc_share_key = kwargs.get('rpc_share_key')
        self.server_uri = kwargs.get('server_uri')

        # Token认证
        self.device_token = kwargs.get('device_token', self.robot_id)
        self.user_token = kwargs.get('user_token', self.user_client_id)

        # 可选配置
        self.config_id = kwargs.get('config_id', '97ab99413570e0887b8474f3aeb6c587')


def validate_task_token(task_token: str) -> None:
    """
    验证 task_token 格式
    
    Args:
        task_token: 任务令牌
        
    Raises:
        ValueError: 如果 token 格式无效
    """
    if not task_token:
        raise ValueError("task_token 不能为空")
    
    if not isinstance(task_token, str):
        raise ValueError(f"task_token 必须是字符串类型，实际类型: {type(task_token).__name__}")
    
    # 验证token长度（应该是16位）
    if len(task_token) != 16:
        raise ValueError(f"无效的 token 格式（应为16位字符），实际长度: {len(task_token)}")
    
    # 验证token只包含字母和数字
    if not task_token.isalnum():
        raise ValueError(f"无效的 token 格式（只能包含字母和数字），实际内容: {task_token[:8]}...")


def validate_api_base_url(api_base_url: str) -> None:
    """
    验证 API 基础 URL 格式
    
    Args:
        api_base_url: API基础URL
        
    Raises:
        ValueError: 如果 URL 格式无效
    """
    if not api_base_url:
        raise ValueError("api_base_url 不能为空")
    
    if not isinstance(api_base_url, str):
        raise ValueError(f"api_base_url 必须是字符串类型，实际类型: {type(api_base_url).__name__}")
    
    # 基本URL格式验证
    api_base_url = api_base_url.strip()
    if not (api_base_url.startswith('http://') or api_base_url.startswith('https://')):
        raise ValueError(f"无效的 URL 格式（必须以 http:// 或 https:// 开头）: {api_base_url[:50]}")


def get_start_params_by_task_token(task_token: str, api_base_url: str) -> dict:
    """
    通过 taskToken 获取机器人启动参数（调用 /robot-start-params 接口）
    
    Args:
        task_token: 任务令牌（16位字符）
        api_base_url: API基础URL
        
    Returns:
        启动参数字典（start_params）
    """
    try:
        # 验证参数格式
        validate_task_token(task_token)
        validate_api_base_url(api_base_url)
        
        # 构建请求URL（GET方法，通过query string传递token）
        endpoint = '/robot-start-params'
        url = f"{api_base_url.rstrip('/')}{endpoint}"
        params = {'token': task_token}
        
        logger.info(f"📡 调用接口获取启动参数: {url}?token={task_token[:8]}...")
        response = requests.get(url, params=params, timeout=30)
        
        # 处理响应
        if response.status_code == 200:
            result = response.json()
            
            # 检查响应格式：{"code": 200, "message": "...", "data": {...}}
            if result.get('code') == 200:
                data = result.get('data', {})
                token_type = data.get('tokenType', '')
                
                # 根据token类型提取启动参数
                if token_type == 'task_token':
                    # 新机制：直接返回完整的启动参数对象
                    start_params = data.get('start_params')
                    if start_params:
                        logger.info(f"✅ 成功获取启动参数 (task_token)")
                        return start_params
                    else:
                        raise Exception("响应中缺少 start_params 字段")
                        
                elif token_type == 'start_params_token':
                    # 旧机制：返回base64编码的参数（暂时不支持，需要时可以添加解码逻辑）
                    logger.warning("收到 start_params_token 类型，暂不支持base64解码")
                    raise Exception("不支持的 token 类型: start_params_token")
                    
                else:
                    raise Exception(f"未知的 token 类型: {token_type}")
                    
            else:
                error_msg = result.get('message') or '未知错误'
                error_code = result.get('code', response.status_code)
                raise Exception(f"服务端返回错误 (code={error_code}): {error_msg}")
        else:
            error_msg = f"HTTP请求失败: {response.status_code}"
            try:
                error_data = response.json()
                error_msg = error_data.get('message') or error_data.get('msg') or error_msg
            except:
                pass
            raise Exception(error_msg)
            
    except requests.exceptions.RequestException as e:
        raise Exception(f"网络请求失败: {str(e)}")
    except Exception as e:
        raise Exception(f"获取启动参数失败: {str(e)}")


def init_browser(target_url: str):
    """初始化浏览器并打开指定网页"""
    if not target_url:
        return
    try:
        logger.info("🌐 正在初始化Chrome浏览器...")
        engine_webdriver.init_webdriver()
        time.sleep(2)  # 等待浏览器初始化完成

        logger.info(f"🌐 正在打开网页 {target_url}")
        open_url(target_url)
        logger.info("✅ 浏览器初始化完成，已打开指定网页")
    except Exception as e:
        logger.error(f"❌ 浏览器初始化失败: {str(e)}")
        import traceback
        traceback.print_exc()


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description='启动原生机器人')
    
    # 必需参数：通过 taskToken 获取配置
    parser.add_argument('--task_token', type=str, required=True, help='任务令牌（16位字符）')
    parser.add_argument('--api_base_url', type=str, required=True, help='API基础URL')
    
    # 可选参数
    parser.add_argument('--config_id', type=str, default='97ab99413570e0887b8474f3aeb6c587', help='配置ID（如果接口未返回则使用此默认值）')
    parser.add_argument('--run_mode', type=str, default='LOCAL', help='运行模式（如果接口未返回则使用此默认值）')
    parser.add_argument('--open_site', type=str, default='', help='启动后自动打开的网址，留空则不打开浏览器')
    parser.add_argument('--log_encrypt', type=str, default='true', choices=['true', 'false'],
                        help='是否启用日志加密（默认: true）')

    args = parser.parse_args()

    # 日志加密已经在导入时设置，这里只是获取状态用于显示
    log_encrypt_enabled = args.log_encrypt.lower() == 'true'
    
    # 参数格式验证（在调用接口之前）
    try:
        validate_task_token(args.task_token)
        validate_api_base_url(args.api_base_url)
        logger.info("✅ 参数格式验证通过")
    except ValueError as e:
        logger.error(f"❌ 参数格式验证失败: {str(e)}")
        sys.exit(1)
    
    # 通过 taskToken 获取启动参数
    logger.info("🔄 使用 taskToken 模式获取启动参数...")
    try:
        start_params = get_start_params_by_task_token(args.task_token, args.api_base_url)
        logger.info("✅ 成功获取启动参数")
    except Exception as e:
        logger.error(f"❌ 获取启动参数失败: {str(e)}")
        import traceback
        traceback.print_exc()
        sys.exit(1)
    
    # 从获取到的参数中提取 run_mode 和 config_id（如果接口返回了则使用接口的值）
    run_mode_value = start_params.get('runMode', args.run_mode)
    config_id_value = start_params.get('configId', args.config_id)
    
    # 处理可能的字段名差异（接口返回的字段名是驼峰命名，需要映射到 snake_case）
    server_uri = start_params.get('serverUri') or start_params.get('mqttServerURI', '')
    instance_id = start_params.get('instanceId') or start_params.get('mqttInstanceId', '')
    
    # 从接口返回的数据中构建配置对象
    robot_config = NativeRobotConfig(
        robot_id=start_params.get('robotId', ''),
        user_id=start_params.get('userId', ''),
        user_client_id=start_params.get('userClientId', ''),
        auto_mm_target_id=start_params.get('autoMmTargetId', ''),
        robot_target_id=start_params.get('robotTargetId', ''),
        access_key_id=start_params.get('accessKeyId', ''),
        access_key_secret=start_params.get('accessToken', ''),  # accessToken 映射到 access_key_secret
        bucket_name=start_params.get('bucketName', ''),
        instance_id=instance_id,
        oss_endpoint=start_params.get('ossEndpoint', ''),
        region_id=start_params.get('regionId', ''),
        rpc_share_key=start_params.get('rpcShareKey', ''),
        server_uri=server_uri,
        config_id=config_id_value
    )
    
    # 验证必需字段
    required_fields = {
        'robot_id': robot_config.robot_id,
        'user_id': robot_config.user_id,
        'user_client_id': robot_config.user_client_id,
        'auto_mm_target_id': robot_config.auto_mm_target_id,
        'robot_target_id': robot_config.robot_target_id,
        'access_key_id': robot_config.access_key_id,
        'access_key_secret': robot_config.access_key_secret,
        'bucket_name': robot_config.bucket_name,
        'instance_id': robot_config.instance_id,
        'server_uri': robot_config.server_uri
    }
    
    missing_fields = [key for key, value in required_fields.items() if not value]
    if missing_fields:
        logger.error(f"❌ 接口返回的启动参数缺少必需字段: {', '.join(missing_fields)}")
        sys.exit(1)

    logger.info("=" * 60)
    logger.info(f"🤖 原生机器人启动中...")
    logger.info(f"   Robot ID: {robot_config.robot_id}")
    logger.info(f"   User ID: {robot_config.user_id}")
    logger.info(f"   User Client ID: {robot_config.user_client_id}")
    logger.info(f"   Robot Target ID: {robot_config.robot_target_id}")
    logger.info(f"   AutoMM Target ID: {robot_config.auto_mm_target_id}")
    logger.info(f"   MQTT Server: {robot_config.server_uri}")
    logger.info(f"   Access Key ID: {robot_config.access_key_id}")
    logger.info(f"   Bucket Name: {robot_config.bucket_name}")
    logger.info(f"   Instance ID: {robot_config.instance_id}")
    logger.info(f"   OSS Endpoint: {robot_config.oss_endpoint}")
    logger.info(f"   Region ID: {robot_config.region_id}")
    logger.info(f"   RPC Share Key: {robot_config.rpc_share_key}")
    logger.info(f"   Config ID: {robot_config.config_id}")
    logger.info(f"   Run Mode: {run_mode_value}")
    logger.info(f"   Log Encryption: {'Enabled' if log_encrypt_enabled else 'Disabled'}")
    logger.info(f"   Open Site: {args.open_site or '未指定'}")
    logger.info("=" * 60)

    # 根据参数决定是否打开浏览器
    if args.open_site:
        threading.Thread(target=init_browser, args=(args.open_site,), daemon=True).start()
    else:
        logger.info("🛈 未指定 open_site 参数，跳过浏览器启动")

    cloud_engine_cfg = CloudEngineConfig()
    # 使用AK/SK认证
    cloud_engine_cfg.access_key_id = robot_config.access_key_id
    cloud_engine_cfg.access_key_secret = ''
    cloud_engine_cfg.access_token = robot_config.access_key_secret
    cloud_engine_cfg.bucket_name = robot_config.bucket_name
    cloud_engine_cfg.device_token = robot_config.robot_id
    cloud_engine_cfg.instance_id = robot_config.instance_id
    cloud_engine_cfg.oss_endpoint = robot_config.oss_endpoint
    cloud_engine_cfg.region_id = robot_config.region_id
    cloud_engine_cfg.rpc_share_key = robot_config.rpc_share_key
    cloud_engine_cfg.server_uri = robot_config.server_uri
    cloud_engine_cfg.run_mode = run_mode_value
    cloud_engine_cfg.function_invoker_cls_list = []
    cloud_engine_cfg.plugin_loader_path = []  # 添加插件加载路径（空列表）
    cloud_engine_cfg.is_self_check_off = False
    cloud_engine_cfg.verify_sign_enable = True

    engine_core = CloudEngineCore()
    context = None


    class ITaskStatusCallback(RpaTaskStatusCallback):
        def on_finish_task(self, result: str):
            logger.info('✅ 任务完成')
            engine_core.destroy_cloud_engine_runtime(context)

        def on_start_task(self):
            logger.info('🚀 任务开始')


    class EngineStatusCallback(EngineRemoteStatusCallback):
        def register_cloud_rpa_complete(self, robot_client_model: RobotClientModel):
            logger.info('✅ 云上执行器注册成功')
            task_input = "{}"
            engine_core.register_task_status_listener(ITaskStatusCallback())
            engine_core.start_communication_with_cloud(engine_core.cloud_engine_context, task_input)
            engine_core.notify_robot_active(robot_config.robot_target_id)

        def register_cloud_rpa_failed(self):
            logger.error('❌ 云上执行器注册失败')

        def on_cloud_process_destroy(self):
            logger.info('🔴 云上执行器已销毁')


    class MyRobotConnectionStatusListener(RobotConnectionStatusListener):
        def connect(self, context: CloudEngineContext):
            logger.info('✅ 已连接到MQTT服务器')
            engine_core.create_cloud_engine_runtime(robot_config.config_id, EngineStatusCallback())

            class RobotContext:
                role = 'robot'
                device_id = ''

            robot_ctx = RobotContext()
            robot_ctx.device_id = robot_config.robot_id

            model = ActivityRobotModel()
            model.init(robot_ctx)

            from_client = f"TP_CHAT_RPA_TASK_CMD/p2p/GID_CHAT_RPA_TASK_CMD@@@{robot_config.user_client_id}"
            to_client = f"TP_CHAT_RPA_TASK_CMD/p2p/GID_CHAT_RPA_TASK_CMD@@@{robot_config.auto_mm_target_id}"

            MqttCommunicationAdapter.get_instance().publish_message(
                from_client=from_client,
                to_client=to_client,
                proto_model=model
            )
            logger.info(f'📢 已发送机器人活动通知')

        def disconnected(self):
            logger.warning('⚠️  与MQTT服务器断开连接')

        def connect_failed(self, exception: str):
            logger.error(f'❌ MQTT连接失败: {exception}')


    try:
        callback = MyRobotConnectionStatusListener()
        engine_core.init_cloud_engine(config=cloud_engine_cfg, callback=callback)
        engine_core.register_task_status_listener(ITaskStatusCallback())
        logger.info('🎉 机器人初始化完成，等待任务...')
        engine_core.wait_until_shutdown()
    except Exception as e:
        logger.error(f'❌ 机器人初始化失败: {str(e)}')
        import traceback

        traceback.print_exc()
        sys.exit(1)
