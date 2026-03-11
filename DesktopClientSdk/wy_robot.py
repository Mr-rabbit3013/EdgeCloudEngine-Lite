# -*- coding:utf-8 -*-
# Time:3/31/25 AM10:05
# Author:秋田
# FileName:main.py
# SoftWare:PyCharm
"""
机器人启动脚本（优化内存使用，降低 OOM 风险）
"""
import gc
import sys
import os
import time

from desktop_client.communications.mqtt_comm_adapter import MqttCommunicationAdapter
from desktop_client.models.activity_robot_model import ActivityRobotModel

import app_configs
from desktop_client.clients.callback.iengine_remote_status_callback import EngineRemoteStatusCallback
from desktop_client.cloud_engine_config import CloudEngineConfig
from desktop_client.cloud_engine_context import CloudEngineContext, logger
from desktop_client.cloud_engine_core import CloudEngineCore
from desktop_client.listeners.robot_channel_status_listener import RobotConnectionStatusListener
from desktop_client.listeners.robot_task_status_listener import RpaTaskStatusCallback
from desktop_client.models.robot_client_model import RobotClientModel

MSG_WATCH_DOG = 9100012
DEF_WATCH_DOG_MAX_TIME = 100000

# 内存监控配置
MAX_MEMORY_MB = 2048  # 默认最大内存限制 2GB
MEMORY_MONITOR_ENABLED = True


def _get_memory_usage_mb():
    """获取当前进程内存使用量（MB）"""
    try:
        if sys.platform == 'linux':
            # Linux 使用 /proc/self/status
            with open('/proc/self/status', 'r') as f:
                for line in f:
                    if line.startswith('VmRSS:'):
                        return int(line.split()[1]) / 1024  # KB to MB
        elif sys.platform == 'darwin':
            # macOS 使用 resource
            usage = resource.getrusage(resource.RUSAGE_SELF)
            return usage.ru_maxrss / 1024  # KB to MB (macOS)
        else:
            # Windows 或其他平台，尝试使用 psutil（可选）
            try:
                import psutil
                process = psutil.Process(os.getpid())
                return process.memory_info().rss / 1024 / 1024  # bytes to MB
            except ImportError:
                # psutil 未安装，返回 0
                return 0
    except Exception:
        return 0


def _force_gc():
    """强制垃圾回收，释放内存"""
    try:
        collected = gc.collect()
        if collected > 0:
            logger.debug(f"垃圾回收释放了 {collected} 个对象")
    except Exception as e:
        logger.warning(f"垃圾回收失败: {e}")


def _check_memory_usage(stage: str):
    """检查内存使用情况"""
    if not MEMORY_MONITOR_ENABLED:
        return
    
    try:
        mem_usage = _get_memory_usage_mb()
        logger.info(f"💾 [{stage}] 当前内存使用: {mem_usage:.1f}MB / {MAX_MEMORY_MB}MB ({mem_usage/MAX_MEMORY_MB*100:.1f}%)")
        
        # 如果内存使用超过80%，触发垃圾回收
        if mem_usage > MAX_MEMORY_MB * 0.8:
            logger.warning(f"⚠️  内存使用率超过80%，触发垃圾回收")
            _force_gc()
            time.sleep(0.2)  # 给GC时间
            mem_after = _get_memory_usage_mb()
            logger.info(f"💾 垃圾回收后内存: {mem_after:.1f}MB (释放: {mem_usage - mem_after:.1f}MB)")
        
        # 如果内存使用超过95%，发出严重警告
        if mem_usage > MAX_MEMORY_MB * 0.95:
            logger.error(f"🚨 内存使用率超过95%！当前: {mem_usage:.1f}MB，可能面临 OOM 风险")
    except Exception as e:
        logger.debug(f"内存检查失败: {e}")


class WyRobotConfig(object):
    robot_target_id = app_configs.targetId

    # user_client_id = 'user_481a2ae4'

    # auto_mm_target_id = 'AutoMM_69e49baf68051710cb49'
    # a ='AutoMM_69e49baf68051710cb49'



    user_client_id = 'user_baec8512_user'
    auto_mm_target_id = 'AutoMM_0a3100a700ea63a138a4'


wy_robot_config = WyRobotConfig()

if __name__ == '__main__':
    try:
        from app_configs import *
        
        # 记录启动前内存
        _check_memory_usage("启动前")
        
        # 阶段1: 初始化云引擎配置（轻量级）
        logger.info("📋 阶段1: 初始化云引擎配置...")
        cloud_engine_cfg = CloudEngineConfig()
        cloud_engine_cfg.access_key_id = access_key_id
        cloud_engine_cfg.access_key_secret = access_key_secret
        cloud_engine_cfg.bucket_name = bucket_name
        cloud_engine_cfg.device_token = wy_robot_config.robot_target_id
        cloud_engine_cfg.user_token = app_configs.clientWebId
        cloud_engine_cfg.function_invoker_cls_list = []
        cloud_engine_cfg.instance_id = app_configs.instance_id
        cloud_engine_cfg.is_self_check_off = False
        cloud_engine_cfg.oss_endpoint = oss_endpoint
        cloud_engine_cfg.region_id = region_id
        cloud_engine_cfg.rpc_share_key = rpc_share_key
        cloud_engine_cfg.run_mode = 'LOCAL'
        cloud_engine_cfg.server_uri = app_configs.mqtt_server_url
        cloud_engine_cfg.verify_sign_enable = True
        _force_gc()
        _check_memory_usage("配置初始化后")
        time.sleep(0.3)
        
        # 阶段2: 创建引擎核心（中等重量级）
        logger.info("🔧 阶段2: 创建引擎核心...")
        engine_core = CloudEngineCore()
        context = None
        _force_gc()
        _check_memory_usage("引擎核心创建后")
        time.sleep(0.3)


        # 阶段3: 定义回调类（轻量级）
        logger.info("🔗 阶段3: 定义回调类...")
        
        class ITaskStatusCallback(RpaTaskStatusCallback):

            def on_finish_task(self, result: str):
                """
                任务完成时调用
                :param result: 任务结果
                """
                logger.info('结束任务')
                engine_core.destroy_cloud_engine_runtime(context)
                pass

            def on_start_task(self):
                """
                任务开始时调用
                """
                logger.info('开始任务')
                pass


        class EngineStatusCallback(EngineRemoteStatusCallback):
            def register_cloud_rpa_complete(self, robot_client_model: RobotClientModel):
                """
                注册 Cloud RPA 完成时调用
                :param robot_client_model: RobotClientModel 对象
                """
                logger.info('云上执行器注册开始')
                task_input = "{}"
                engine_core.register_task_status_listener(ITaskStatusCallback())
                engine_core.start_communication_with_cloud(engine_core.cloud_engine_context, task_input)

                engine_core.notify_robot_active(wy_robot_config.robot_target_id)

            def register_cloud_rpa_failed(self):
                """
                注册 Cloud RPA 失败时调用
                """
                logger.error('云上执行器创建失败')

            def on_cloud_process_destroy(self):
                """
                Cloud 进程销毁时调用
                """
                logger.info('云上执行器已经销毁')


        class MyRobotConnectionStatusListener(RobotConnectionStatusListener):
            def connect(self, context: CloudEngineContext):
                """
                链接状态变化，与Cloud RPA运行时
                :param context: CloudRpaContext 对象
                """
                logger.info('链接到了服务器')
                engine_core.create_cloud_engine_runtime("97ab99413570e0887b8474f3aeb6c587", EngineStatusCallback())

                class RobotId():
                    role = 'robot'
                    device_id = ''

                robot_context = RobotId()
                robot_context.device_id = wy_robot_config.robot_target_id
                model = ActivityRobotModel()
                model.init(robot_context)
                MqttCommunicationAdapter.get_instance().publish_message(
                    from_client=f"TP_CHAT_RPA_TASK_CMD/p2p/GID_CHAT_RPA_TASK_CMD@@@{wy_robot_config.user_client_id}",
                    to_client=f"TP_CHAT_RPA_TASK_CMD/p2p/GID_CHAT_RPA_TASK_CMD@@@{wy_robot_config.auto_mm_target_id}",
                    proto_model=model
                )

            def disconnected(self):
                """
                与服务断开连接，长连接
                """
                logger.warning('与服务器断开连接')
                pass

            def connect_failed(self, exception: str):
                """
                连接失败
                :param exception: 异常信息
                """
                logger.error(f'与服务器链接失败: {exception}')
                pass
        
        _force_gc()
        _check_memory_usage("回调类定义后")
        time.sleep(0.3)
        
        # 阶段4: 初始化云引擎（重量级，可能加载插件等）
        logger.info("🚀 阶段4: 初始化云引擎...")
        callback = MyRobotConnectionStatusListener()
        engine_core.init_cloud_engine(config=cloud_engine_cfg, callback=callback)
        _force_gc()
        _check_memory_usage("云引擎初始化后")
        time.sleep(0.3)
        
        # 阶段5: 注册任务监听器
        logger.info("📝 阶段5: 注册任务监听器...")
        engine_core.register_task_status_listener(ITaskStatusCallback())
        _force_gc()
        _check_memory_usage("任务监听器注册后")
        
        logger.info('🎉 机器人初始化完成，等待任务...')
        _check_memory_usage("启动完成")
        # 主线程保活：阻塞直到收到退出信号，避免主线程退出导致线程池/解释器异常
        engine_core.wait_until_shutdown()
    except MemoryError as e:
        logger.error(f'❌ 内存不足，机器人初始化失败: {str(e)}')
        _force_gc()
        _check_memory_usage("内存错误后")
        raise
    except Exception as e:
        logger.error(f'❌ 机器人初始化失败: {str(e)}')
        import traceback
        traceback.print_exc()
        _force_gc()
        raise
