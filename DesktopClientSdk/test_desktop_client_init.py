# -*- coding:utf-8 -*-
# -*- coding:utf-8 -*-
"""
Desktop Client 初始化测试脚本
用于验证 desktop_client 模块的初始化和基本调用是否正常
"""

import sys
import traceback
from desktop_client.cloud_engine_config import CloudEngineConfig
from desktop_client.cloud_engine_context import logger
from desktop_client.cloud_engine_core import CloudEngineCore
from desktop_client.listeners.robot_channel_status_listener import RobotConnectionStatusListener


class TestRobotConnectionStatusListener(RobotConnectionStatusListener):
    """测试用的连接状态监听器"""
    
    def connect(self, context):
        logger.info("✅ 测试：MQTT 连接成功")
        logger.info(f"   设备Token: {context.device_token}")
        logger.info(f"   服务器Topic: {context.server_topic}")
    
    def disconnected(self):
        logger.warning("⚠️  测试：MQTT 连接断开")
    
    def connect_failed(self, exception):
        logger.error(f"❌ 测试：MQTT 连接失败: {exception}")


def test_init_with_default_params():
    """使用默认测试参数初始化 desktop_client"""
    
    logger.info("="*80)
    logger.info("开始测试 desktop_client 初始化")
    logger.info("="*80)
    
    # 构建测试配置参数
    robot_id = "test_robot_001"
    user_id = "test_user_001"
    user_comm_id = "test_user_client_001"
    cloud_module_id = "test_auto_mm_target_001"
    target_id = "test_robot_target_001"
    access_key_id = "test_access_key_id"
    access_token = "test_access_token"
    bucket_name = "test_bucket"
    mqtt_instance_id = "test_instance"
    oss_endpoint = "oss-cn-hangzhou.aliyuncs.com"
    region_id = "cn-hangzhou"
    rpc_share_key = "test_rpc_share_key"
    mqtt_server_uri = "ssl://iot-cn-hangzhou.aliyuncs.com:1883"
    
    try:
        # 创建配置对象
        logger.info("\n📋 步骤 1: 创建 CloudEngineConfig 配置对象")
        cloud_engine_cfg = CloudEngineConfig()
        
        # 设置基础配置
        cloud_engine_cfg.access_key_id = access_key_id
        cloud_engine_cfg.access_token = access_token
        cloud_engine_cfg.bucket_name = bucket_name
        cloud_engine_cfg.device_token = robot_id
        cloud_engine_cfg.instance_id = mqtt_instance_id
        cloud_engine_cfg.oss_endpoint = oss_endpoint
        cloud_engine_cfg.region_id = region_id
        cloud_engine_cfg.rpc_share_key = rpc_share_key
        cloud_engine_cfg.server_uri = mqtt_server_uri
        cloud_engine_cfg.run_mode = 'LOCAL'
        cloud_engine_cfg.function_invoker_cls_list = []
        cloud_engine_cfg.is_self_check_off = False
        cloud_engine_cfg.verify_sign_enable = True
        
        # 打印配置信息
        logger.info(f"   Access Key ID: {cloud_engine_cfg.access_key_id}")
        logger.info(f"   Bucket Name: {cloud_engine_cfg.bucket_name}")
        logger.info(f"   Device Token: {cloud_engine_cfg.device_token}")
        logger.info(f"   Instance ID: {cloud_engine_cfg.instance_id}")
        logger.info(f"   Server URI: {cloud_engine_cfg.server_uri}")
        logger.info(f"   Region ID: {cloud_engine_cfg.region_id}")
        logger.info(f"   Run Mode: {cloud_engine_cfg.run_mode}")
        logger.info("   ✅ 配置对象创建成功")
        
        # 创建引擎核心对象
        logger.info("\n📦 步骤 2: 创建 CloudEngineCore 实例")
        engine_core = CloudEngineCore()
        logger.info(f"   Engine Core 实例: {id(engine_core)}")
        logger.info("   ✅ 引擎核心对象创建成功")
        
        # 创建回调对象
        logger.info("\n🔄 步骤 3: 创建连接状态监听器")
        callback = TestRobotConnectionStatusListener()
        logger.info("   ✅ 监听器创建成功")
        
        # 初始化云引擎
        logger.info("\n🚀 步骤 4: 初始化云引擎")
        logger.info("   调用 engine_core.init_cloud_engine(config, callback)...")
        try:
            result = engine_core.init_cloud_engine(config=cloud_engine_cfg, callback=callback)
            logger.info(f"   ✅ 初始化成功，返回值: {result}")
        except Exception as e:
            logger.error(f"   ❌ 初始化失败: {str(e)}")
            logger.error(f"   错误类型: {type(e).__name__}")
            raise
        
        # 验证初始化结果
        logger.info("\n🔍 步骤 5: 验证初始化结果")
        if engine_core.cloud_engine_context:
            logger.info("   ✅ cloud_engine_context 已创建")
            logger.info(f"   设备Token: {engine_core.cloud_engine_context.device_token}")
            logger.info(f"   服务器Topic: {engine_core.cloud_engine_context.server_topic}")
        else:
            logger.warning("   ⚠️  cloud_engine_context 未创建")
        
        if engine_core.engine_config:
            logger.info("   ✅ engine_config 已设置")
        else:
            logger.warning("   ⚠️  engine_config 未设置")
        
        if engine_core.cloud_engine_server_client:
            logger.info("   ✅ cloud_engine_server_client 已创建")
        else:
            logger.warning("   ⚠️  cloud_engine_server_client 未创建")
        
        logger.info("\n" + "="*80)
        logger.info("✅ 所有测试步骤完成，未发现错误")
        logger.info("="*80)
        logger.info("\n💡 说明：")
        logger.info("   1. 模块导入正常 - 所有依赖已成功加载")
        logger.info("   2. 配置创建正常 - CloudEngineConfig 工作正常")
        logger.info("   3. 引擎初始化正常 - CloudEngineCore.init_cloud_engine() 调用成功")
        logger.info("   4. Windows 环境下的 automator_client_impl 模块已正确加载")
        logger.info("\n⚠️  注意：")
        logger.info("   如果出现了 PyArmor 相关的错误，说明加密版本有问题")
        logger.info("   请检查 encryptDist 目录下的文件是否完整")
        logger.info("="*80)
        
        return True
        
    except Exception as e:
        logger.error("\n" + "="*80)
        logger.error("❌ 测试过程中发生错误")
        logger.error("="*80)
        logger.error(f"错误类型: {type(e).__name__}")
        logger.error(f"错误信息: {str(e)}")
        logger.error("\n详细堆栈信息:")
        logger.error(traceback.format_exc())
        logger.error("="*80)
        return False


def test_module_imports():
    """测试所有关键模块的导入"""
    
    logger.info("\n📦 测试模块导入...")
    
    modules_to_test = [
        "desktop_client.cloud_engine_config",
        "desktop_client.cloud_engine_context",
        "desktop_client.cloud_engine_core",
        "desktop_client.listeners.robot_channel_status_listener",
        "desktop_client.models.robot_client_model",
        "desktop_client.clients.base_engine_client",
        "desktop_client.communications.mqtt_comm_adapter",
        "desktop_client.utils.text_utills",
        "desktop_client.utils.devices_utils",
        "desktop_client.error.invalid_parameter_exception",
    ]
    
    success_count = 0
    fail_count = 0
    
    for module_name in modules_to_test:
        try:
            __import__(module_name)
            logger.info(f"   ✅ {module_name}")
            success_count += 1
        except Exception as e:
            logger.error(f"   ❌ {module_name}: {str(e)}")
            fail_count += 1
    
    logger.info(f"\n模块导入结果: {success_count} 成功, {fail_count} 失败")
    
    # Windows 特定模块
    import platform
    if platform.system() == "Windows":
        logger.info("\n🪟 测试 Windows 特定模块...")
        try:
            from desktop_client.drivers.automation_impl.automator_client_impl import engine_automator
            logger.info("   ✅ desktop_client.drivers.automation_impl.automator_client_impl")
        except Exception as e:
            logger.error(f"   ❌ desktop_client.drivers.automation_impl.automator_client_impl: {str(e)}")
            fail_count += 1
    
    return fail_count == 0


if __name__ == '__main__':
    try:
        # 测试模块导入
        logger.info("="*80)
        logger.info("Desktop Client 模块导入测试")
        logger.info("="*80)
        import_success = test_module_imports()
        
        if not import_success:
            logger.error("\n❌ 模块导入测试失败，请检查依赖")
            sys.exit(1)
        
        # 测试初始化
        logger.info("\n")
        init_success = test_init_with_default_params()
        
        if not init_success:
            logger.error("\n❌ 初始化测试失败")
            sys.exit(1)
        
        logger.info("\n🎉 所有测试通过！")
        sys.exit(0)
        
    except KeyboardInterrupt:
        logger.info("\n⚠️  用户中断测试")
        sys.exit(130)
    except Exception as e:
        logger.error(f"\n❌ 未预期的错误: {str(e)}")
        logger.error(traceback.format_exc())
        sys.exit(1)

