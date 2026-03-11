# -*- coding:utf-8 -*-
# Time:3/31/25 AM10:05
# Author:秋田
# FileName:main.py
# SoftWare:PyCharm
from auto_engine_client.communications.mqtt_comm_adapter import MqttCommunicationAdapter
from auto_engine_client.models.activity_robot_model import ActivityRobotModel

import app_configs
from auto_engine_client.clients.callback.iengine_remote_status_callback import EngineRemoteStatusCallback
from auto_engine_client.cloud_engine_config import CloudEngineConfig
from auto_engine_client.cloud_engine_context import CloudEngineContext, logger
from auto_engine_client.cloud_engine_core import CloudEngineCore
from auto_engine_client.listeners.robot_channel_status_listener import RobotConnectionStatusListener
from auto_engine_client.listeners.robot_task_status_listener import RpaTaskStatusCallback
from auto_engine_client.models.robot_client_model import RobotClientModel

MSG_WATCH_DOG = 9100012
DEF_WATCH_DOG_MAX_TIME = 100000


class WyRobotConfig(object):
    robot_target_id = app_configs.targetId

    # user_client_id = 'user_481a2ae4'

    # auto_mm_target_id = 'AutoMM_69e49baf68051710cb49'
    # a ='AutoMM_69e49baf68051710cb49'



    user_client_id = 'user_f8b83750'
    auto_mm_target_id = 'AutoMM_76826120ea034027f04a'


wy_robot_config = WyRobotConfig()

if __name__ == '__main__':
    from app_configs import *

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
    # 创建一个 MyCloudRpaCallback 实例
    engine_core = CloudEngineCore()
    context = None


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
            print('云上执行器注册开始')
            task_input = "{}"
            engine_core.register_task_status_listener(ITaskStatusCallback())
            engine_core.start_communication_with_cloud(engine_core.cloud_engine_context, task_input)

            engine_core.notify_robot_active(wy_robot_config.robot_target_id)

        def register_cloud_rpa_failed(self):
            """
            注册 Cloud RPA 失败时调用
            """
            print('云上执行器创建失败')

        def on_cloud_process_destroy(self):
            """
            Cloud 进程销毁时调用
            """
            print('云上执行器已经销毁')


    class MyRobotConnectionStatusListener(RobotConnectionStatusListener):
        def connect(self, context: CloudEngineContext):
            """
            链接状态变化，与Cloud RPA运行时
            :param context: CloudRpaContext 对象
            """
            print('链接到了服务器21')
            engine_core.create_cloud_engine_runtime("97ab99413570e0887b8474f3aeb6c587", EngineStatusCallback())

            class RobotId():
                role = 'robot'
                device_id = ''

            context = RobotId()
            context.device_id = wy_robot_config.robot_target_id
            model = ActivityRobotModel()
            model.init(context)
            MqttCommunicationAdapter.get_instance().publish_message(
                from_client=f"TP_CHAT_RPA_TASK_CMD/p2p/GID_CHAT_RPA_TASK_CMD@@@{wy_robot_config.user_client_id}",
                to_client=f"TP_CHAT_RPA_TASK_CMD/p2p/GID_CHAT_RPA_TASK_CMD@@@{wy_robot_config.auto_mm_target_id}",
                proto_model=model
            )

        def disconnected(self):
            """
            与服务断开连接，长连接
            """
            print('与服务器断开连接')
            pass

        def connect_failed(self, exception: str):
            """
            连接失败
            :param exception: 异常信息
            """
            print('与服务器链接失败')
            pass


    callback = MyRobotConnectionStatusListener()
    engine_core.init_cloud_engine(config=cloud_engine_cfg, callback=callback)
    engine_core.register_task_status_listener(ITaskStatusCallback())
    # 主线程保活：阻塞直到收到退出信号
    engine_core.wait_until_shutdown()
