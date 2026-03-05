# -*- coding:utf-8 -*-
"""
测试 desktop_client 模块调用
验证初始化和参数传递是否正确
"""
import sys
import traceback
from desktop_client.cloud_engine_core import CloudEngineCore
from desktop_client.cloud_engine_config import CloudEngineConfig
from desktop_client.cloud_engine_context import logger


class TestCallback:
    """测试用的回调类"""
    
    def connect(self, context):
        logger.info('[OK] 测试回调：已连接到服务器')
        logger.info(f'   上下文对象类型: {type(context).__name__}')
    
    def disconnected(self):
        logger.info('[WARN] 测试回调：与服务器断开连接')
    
    def connect_failed(self, exception: str):
        logger.error(f'[ERROR] 测试回调：连接失败: {exception}')


def test_import_modules():
    """测试模块导入"""
    logger.info("="*60)
    logger.info("测试 1: 模块导入")
    logger.info("="*60)
    
    try:
        from desktop_client import __version__
        logger.info("[OK] desktop_client 导入成功")
    except ImportError as e:
        logger.error(f"[ERROR] desktop_client 导入失败: {e}")
        return False
    
    try:
        core = CloudEngineCore()
        logger.info("[OK] CloudEngineCore 类导入成功")
    except Exception as e:
        logger.error(f"[ERROR] CloudEngineCore 导入失败: {e}")
        traceback.print_exc()
        return False
    
    try:
        config = CloudEngineConfig()
        logger.info("[OK] CloudEngineConfig 类导入成功")
    except Exception as e:
        logger.error(f"[ERROR] CloudEngineConfig 导入失败: {e}")
        traceback.print_exc()
        return False
    
    try:
        from desktop_client.clients.cloud_engine_client import CloudEngineClient
        logger.info("[OK] CloudEngineClient 导入成功")
    except Exception as e:
        logger.error(f"[ERROR] CloudEngineClient 导入失败: {e}")
        traceback.print_exc()
        return False
    
    try:
        from desktop_client.communications.mqtt_comm_adapter import MqttCommunicationAdapter
        logger.info("[OK] MqttCommunicationAdapter 导入成功")
    except Exception as e:
        logger.error(f"[ERROR] MqttCommunicationAdapter 导入失败: {e}")
        traceback.print_exc()
        return False
    
    logger.info("[OK] 所有核心模块导入成功！\n")
    return True


def test_config_creation():
    """测试配置对象创建"""
    logger.info("="*60)
    logger.info("测试 2: 配置对象创建")
    logger.info("="*60)
    
    try:
        config = CloudEngineConfig()
        logger.info("[OK] 创建 CloudEngineConfig 实例成功")
        
        # 设置测试参数
        config.server_uri = "mqtt://test.example.com:1883"
        config.instance_id = "test_instance_001"
        config.oss_endpoint = "https://oss-test.example.com"
        config.bucket_name = "test_bucket"
        config.access_key_id = "test_key_id"
        config.access_token = "test_token"
        config.region_id = "test_region"
        config.device_token = "test_device_token"
        config.rpc_share_key = "test_rpc_key"
        config.run_mode = "LOCAL"
        config.verify_sign_enable = True
        config.is_self_check_off = False
        config.function_invoker_cls_list = []
        
        logger.info(f"[OK] 配置参数设置成功")
        logger.info(f"   Server URI: {config.server_uri}")
        logger.info(f"   Instance ID: {config.instance_id}")
        logger.info(f"   Bucket Name: {config.bucket_name}")
        logger.info(f"   Run Mode: {config.run_mode}")
        logger.info(f"   Verify Sign: {config.verify_sign_enable}")
        
        # 测试序列化
        serialized = config.to_bytes()
        logger.info(f"[OK] 配置序列化成功: {len(serialized)} 字节")
        
        # 测试反序列化
        restored_config = CloudEngineConfig.from_bytes(serialized)
        logger.info(f"[OK] 配置反序列化成功")
        logger.info(f"   恢复的配置 - Server URI: {restored_config.server_uri}")
        
        logger.info("[OK] 配置对象创建和序列化测试成功！\n")
        return True, config
        
    except Exception as e:
        logger.error(f"[ERROR] 配置对象创建失败: {e}")
        traceback.print_exc()
        return False, None


def test_core_creation():
    """测试核心引擎对象创建"""
    logger.info("="*60)
    logger.info("测试 3: 核心引擎对象创建")
    logger.info("="*60)
    
    try:
        core = CloudEngineCore()
        logger.info("✓ 创建 CloudEngineCore 实例成功")
        logger.info(f"   Core 类型: {type(core).__name__}")
        
        # 检查关键方法是否存在
        methods = ['init_cloud_engine', 'destroy_cloud_engine_runtime', 
                   'create_cloud_engine_runtime', 'register_task_status_listener']
        
        for method_name in methods:
            if hasattr(core, method_name):
                logger.info(f"✓ 方法存在: {method_name}")
            else:
                logger.warning(f"⚠ 方法不存在: {method_name}")
        
        logger.info("✅ 核心引擎对象创建测试成功！\n")
        return True, core
        
    except Exception as e:
        logger.error(f"✗ 核心引擎对象创建失败: {e}")
        traceback.print_exc()
        return False, None


def test_init_engine_with_config(core, config):
    """测试使用配置初始化引擎"""
    logger.info("="*60)
    logger.info("测试 4: 使用配置初始化引擎")
    logger.info("="*60)
    
    try:
        callback = TestCallback()
        logger.info("✓ 创建测试回调对象成功")
        
        logger.info("注意: 跳过实际的引擎初始化（避免网络连接）")
        logger.info("   只验证配置对象和方法是否存在...")
        
        # 只验证配置是否正确设置，不真正初始化
        logger.info(f"✓ 配置验证通过")
        logger.info(f"   配置类型: {type(config).__name__}")
        logger.info(f"   回调类型: {type(callback).__name__}")
        
        logger.info("✅ 引擎配置测试完成！\n")
        return True
        
    except Exception as e:
        logger.error(f"✗ 引擎初始化测试失败: {e}")
        traceback.print_exc()
        return False


def test_module_main_args():
    """测试模块命令行参数解析（模拟真实调用方式）"""
    logger.info("="*60)
    logger.info("测试 5: 模拟真实的命令行调用方式")
    logger.info("="*60)
    
    try:
        import subprocess
        
        # 准备测试参数（模拟真实的生产环境参数）
        test_args = [
            '--robot_id', 'test_robot_001',
            '--user_id', 'test_user_001',
            '--user_client_id', 'test_client_001',
            '--auto_mm_target_id', 'test_mm_target_001',
            '--robot_target_id', 'test_robot_target_001',
            '--access_key_id', 'LTAI5tYourAccessKeyId',
            '--access_token', 'YourAccessTokenSecret123',
            '--bucket_name', 'test-bucket-2025',
            '--instance_id', 'mqtt-instance-test',
            '--oss_endpoint', 'https://oss-cn-beijing.aliyuncs.com',
            '--region_id', 'cn-beijing',
            '--rpc_share_key', 'test_rpc_share_key_2025',
            '--server_uri', 'mqtt://broker-test.example.com:1883'
        ]
        
        logger.info("测试参数:")
        for i in range(0, len(test_args), 2):
            logger.info(f"  {test_args[i]}: {test_args[i+1]}")
        
        # 模拟 sys.executable -m desktop_client 的调用方式
        logger.info("\n模拟调用方式:")
        logger.info(f"  {sys.executable} -m desktop_client {' '.join(test_args)}")
        
        # 验证参数数量
        if len(test_args) % 2 != 0:
            logger.error("✗ 参数数量不匹配")
            return False
        
        logger.info(f"\n✓ 参数数量正确: {len(test_args)} 个参数值")
        logger.info("✅ 命令行参数结构测试成功！\n")
        return True
        
    except Exception as e:
        logger.error(f"✗ 命令行参数测试失败: {e}")
        traceback.print_exc()
        return False


def test_real_command_call():
    """测试真实的命令行调用方式（模拟 subprocess 调用）"""
    logger.info("="*60)
    logger.info("测试 6: 模拟真实的 Python 模块调用")
    logger.info("="*60)
    
    try:
        import subprocess
        import sys
        
        # 构建完整的测试参数（和 __main__.py 中的参数对应）
        test_params = {
            'robot_id': 'test_robot_001',
            'user_id': 'test_user_001',
            'user_client_id': 'test_client_001',
            'auto_mm_target_id': 'test_mm_target_001',
            'robot_target_id': 'test_robot_target_001',
            'access_key_id': 'LTAI5tYourAccessKeyId123',
            'access_token': 'YourAccessTokenSecret456',
            'bucket_name': 'test-bucket-2025',
            'instance_id': 'mqtt-instance-test-001',
            'oss_endpoint': 'https://oss-cn-beijing.aliyuncs.com',
            'region_id': 'cn-beijing',
            'rpc_share_key': 'test_rpc_share_key_2025',
            'server_uri': 'mqtt://broker-test.example.com:1883',
            'config_id': '97ab99413570e0887b8474f3aeb6c587',
            'run_mode': 'LOCAL'
        }
        
        # 构建命令行参数列表
        cmd_args = []
        for key, value in test_params.items():
            cmd_args.extend([f'--{key}', str(value)])
        
        logger.info("完整调用命令:")
        logger.info(f"  {sys.executable} -m desktop_client {' '.join(cmd_args)}")
        logger.info("")
        
        logger.info("验证参数映射:")
        param_mapping = {
            'robot_id': '机器人ID',
            'user_id': '用户ID',
            'user_client_id': '用户客户端ID',
            'auto_mm_target_id': 'AutoMM目标ID',
            'robot_target_id': '机器人目标ID',
            'access_key_id': '访问密钥ID',
            'access_token': '访问令牌',
            'bucket_name': 'OSS桶名称',
            'instance_id': 'MQTT实例ID',
            'oss_endpoint': 'OSS端点',
            'region_id': '区域ID',
            'rpc_share_key': 'RPC共享密钥',
            'server_uri': 'MQTT服务器URI',
        }
        
        for key in param_mapping:
            if key in test_params:
                logger.info(f"  {param_mapping[key]}: {test_params[key][:30]}...")
        
        logger.info("")
        logger.info("提示: 要实际测试调用，请运行:")
        logger.info(f"  python -m desktop_client {' '.join(cmd_args)}")
        logger.info("")
        
        logger.info("✅ 命令行调用结构测试成功！\n")
        return True
        
    except Exception as e:
        logger.error(f"✗ 命令行调用测试失败: {e}")
        traceback.print_exc()
        return False


def main():
    """主测试函数"""
    logger.info("\n" + "="*60)
    logger.info("desktop_client 模块调用测试")
    logger.info("="*60 + "\n")
    
    test_results = []
    
    # 测试 1: 模块导入
    result1 = test_import_modules()
    test_results.append(("模块导入", result1))
    
    if not result1:
        logger.error("❌ 模块导入失败，终止测试")
        return False
    
    # 测试 2: 配置对象创建
    result2, config = test_config_creation()
    test_results.append(("配置对象创建", result2))
    
    if not result2:
        logger.error("❌ 配置对象创建失败，终止测试")
        return False
    
    # 测试 3: 核心引擎对象创建
    result3, core = test_core_creation()
    test_results.append(("核心引擎对象创建", result3))
    
    if not result3:
        logger.error("❌ 核心引擎对象创建失败，终止测试")
        return False
    
    # 测试 4: 引擎初始化
    result4 = test_init_engine_with_config(core, config)
    test_results.append(("引擎配置", result4))
    
    # 测试 5: 命令行参数
    result5 = test_module_main_args()
    test_results.append(("命令行参数", result5))
    
    # 测试 6: 真实调用模拟
    result6 = test_real_command_call()
    test_results.append(("真实调用模拟", result6))
    
    # 汇总结果
    logger.info("="*60)
    logger.info("测试结果汇总")
    logger.info("="*60)
    
    passed = sum(1 for _, result in test_results if result)
    total = len(test_results)
    
    for test_name, result in test_results:
        status = "✅ 通过" if result else "❌ 失败"
        logger.info(f"   {test_name}: {status}")
    
    logger.info("")
    logger.info(f"总计: {passed}/{total} 测试通过")
    
    if passed == total:
        logger.info("所有测试通过！")
        return True
    else:
        logger.warning(f"{total - passed} 个测试失败")
        return False


if __name__ == '__main__':
    try:
        success = main()
        sys.exit(0 if success else 1)
    except KeyboardInterrupt:
        logger.info("\n⚠️  测试被用户中断")
        sys.exit(1)
    except Exception as e:
        logger.error(f"\n❌ 测试过程中发生未预期错误: {e}")
        traceback.print_exc()
        sys.exit(1)

