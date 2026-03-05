# -*- coding:utf-8 -*-
# Time:3/31/25 AM10:05
# Author:秋田
# FileName:native_robot.py
# SoftWare:PyCharm
# 作者注释：
"""
如果你喜欢AutoBee的设计思路，想要仿照，请记得感谢某商的管经理和钱主管，正因为他们的无私奉献，给予AutoBee最鲜活的生命体，
跪着当狗，跟一堆废物队友，不如站起来，你们菜了点，我可爱的前同事们，你们应该庆幸爸爸没有更多的兵，
如果爸爸有兵，有钱，爸爸就可以让俩老东西感受一下 AI+自动化+容器+蜂群 真正的潜力，蜂群不仅仅是电脑、手机，亦或是其他。

最后出门的时候感谢某龙空间、某巴的兄弟提供几百个账号打磨执行规模化，没有你们给阿狗提供子弹，茁壮发展，不可能实现技术落地。
在某商，这叫AutoGo,出去换个皮，照样混，某厂两年晋升一级的职级，还要跪老板拍马屁，听话的风格就留给在厂的兄弟
感谢某厂收留5年，职级改革那一年，便是AutoBee技术的元年，我凭本事落地的端云交互式容器自动化，凭本事摁死XX云桌面的增长，
秋田膝下有黄金，最喜恩怨分明，最喜专治经理不服。
"""
"""
原生机器人入口脚本
使用Token认证模式，从命令行参数获取 taskToken，然后通过接口获取实际配置
"""
import sys
import argparse

# 在导入 logger 之前先解析参数以设置加密选项
_parser = argparse.ArgumentParser(description='启动原生机器人', add_help=False)
_parser.add_argument('--log_encrypt', type=str, default='true', choices=['true', 'false'],
                     help='是否启用日志加密（默认: true）')
_pre_args, _ = _parser.parse_known_args()

# 设置日志加密开关（在导入 logger 之前）
from desktop_client.logger import _initialize_logger
_log_encrypt_enabled = _pre_args.log_encrypt.lower() == 'true'
_initialize_logger(encrypt_enabled=_log_encrypt_enabled)

# 导入启动器模块
from desktop_client.robot_launcher import (
    NativeRobotConfig,
    validate_task_token,
    validate_api_base_url,
    get_start_params_by_task_token,
    RobotLauncher
)
from desktop_client.cloud_engine_context import logger


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description='启动原生机器人')
    # 基本参数
    parser.add_argument('--robot_id', type=str, required=False, help='机器人ID')
    parser.add_argument('--user_id', type=str, required=False, help='用户ID')
    parser.add_argument('--user_client_id', type=str, required=False, help='用户客户端ID')

    # 必需参数：通过 taskToken 获取配置
    parser.add_argument('--task_token', type=str, required=True, help='任务令牌（16位字符）')
    parser.add_argument('--api_base_url', type=str, required=True, help='API基础URL')
    
    # 可选参数
    parser.add_argument('--config_id', type=str, default='97ab99413570e0887b8474f3aeb6c587', help='配置ID（如果接口未返回则使用此默认值）')
    parser.add_argument('--run_mode', type=str, default='LOCAL', help='运行模式（如果接口未返回则使用此默认值）')
    parser.add_argument('--open_site', type=str, default='', help='启动后自动打开的网址，留空则不打开浏览器')
    parser.add_argument('--log_encrypt', type=str, default='true', choices=['true', 'false'],
                        help='是否启用日志加密（默认: true）')
    parser.add_argument('--fullscreen', action='store_true', default=False,
                        help='浏览器是否以全屏形式展示（默认: False）')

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
    logger.info(f"   Fullscreen: {'Enabled' if args.fullscreen else 'Disabled'}")
    logger.info("=" * 60)

    # 使用启动器启动机器人
    try:
        launcher = RobotLauncher(
            robot_config=robot_config,
            run_mode=run_mode_value,
            open_site=args.open_site,
            fullscreen=args.fullscreen
        )
        launcher.start()
    except Exception as e:
        logger.error(f'❌ 机器人启动失败: {str(e)}')
        import traceback
        traceback.print_exc()
        sys.exit(1)
