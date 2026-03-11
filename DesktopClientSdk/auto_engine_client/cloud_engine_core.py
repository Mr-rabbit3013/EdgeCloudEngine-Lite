# -*- coding:utf-8 -*-
# Time:1/24/25 PM1:35
# Author:秋田
# FileName:cloud_engine_core.py
# SoftWare:PyCharm
import platform
import sys
import threading
import time
import uuid
from typing import Optional

from auto_engine_client.client_context import SyncAutoContext
from auto_engine_client.execute.execute_local_script_mode import init_execute_plugin_config
from auto_engine_client.models.action_event_model import ActionEventModel
from func_timeout import func_set_timeout

from auto_engine_client.clients.base_engine_client import BaseEngineClient
from auto_engine_client.clients.callback.iengine_remote_status_callback import EngineRemoteStatusCallback
from auto_engine_client.clients.cloud_engine_client import CloudEngineClient, WebSocketCloudEngineClient, wait_until_shutdown as _wait_until_shutdown
from auto_engine_client.clients.cloud_engine_server_client import CloudEngineServiceClient, WebSocketCloudEngineServiceClient
from auto_engine_client.cloud_engine_config import CloudEngineConfig
from auto_engine_client.cloud_engine_context import CloudEngineContext, logger
from auto_engine_client.communications.base_comm_adapter import CommunicationConfig
from auto_engine_client.communications.mqtt_comm_adapter import MqttCommunicationAdapter
from auto_engine_client.communications.websocket_comm_adapter import WebSocketCommunicationAdapter
from auto_engine_client.drivers.webdriver_impl.webdriver_impl import engine_webdriver
from auto_engine_client.error.invalid_parameter_exception import InvalidParameterException
from auto_engine_client.listeners.robot_channel_status_listener import RobotConnectionStatusListener
from auto_engine_client.listeners.robot_execute_listener import RobotExecuteListener
from auto_engine_client.listeners.robot_task_status_listener import RpaTaskStatusCallback
from auto_engine_client.models.activity_devicesInfo_model import ActivityDevicesInfoModel
from auto_engine_client.models.activity_robot_model import ActivityRobotModel
from auto_engine_client.models.de_activity_devices_model import DeActivityDevicesModel
from auto_engine_client.models.robot_check_health_model import RobotCheckHealthModel
from auto_engine_client.models.robot_client_model import RobotClientModel
from auto_engine_client.models.robot_ready_model import RobotReadyModel
from auto_engine_client.utils.devices_utils import DeviceUtils
from auto_engine_client.utils.text_utills import TextUtils
from auto_engine_client.utils.watch_dog import Watchdog
from engine_bridge.cloud_bridge.engine_context import EngineSupportType, EngineSupportConnectType

MSG_WATCH_DOG = 9100012
DEF_WATCH_DOG_MAX_TIME = 30
watch_dog = Watchdog(DEF_WATCH_DOG_MAX_TIME)

DEF_ASSIGNMENT_CONTEXT_METHOD = "assignment_context_reversal_callback"
DEF_QUERY_CONTEXT_METHOD = "query_context_reversal_callback"
DEF_SYNC_CONTEXT_METHOD = "sync_context_reversal_callback"


class CloudEngineCore(object):
    TAG = "CloudRpaImpl"
    KEY_SERVER_CLIENT_ID = "GID_CHAT_RPA_TASK_CMD@@@"
    KEY_SERVER_TOPIC = "TP_CHAT_RPA_DEVICE/p2p/GID_CHAT_RPA_TASK_CMD@@@"
    KEY_DEVICE_TOPIC = "TP_CHAT_RPA_DEVICE"
    DEF_MODE_TYPE_MQTT = "mqtt"
    DEF_MODE_TYPE_WEBSOCKET = "websocket"

    def create_new_client(self, modelType: str, clientTopic: str, pushTopic: str) -> Optional[
        BaseEngineClient]:
        if modelType == self.DEF_MODE_TYPE_MQTT or modelType == self.DEF_MODE_TYPE_WEBSOCKET:
            config = CommunicationConfig()
            config.topic = clientTopic
            config.push_topic = pushTopic
            config.trace_id = self.cloud_engine_server_client.trace_id if self.cloud_engine_server_client else ""
            config.service_trace_id = self.cloud_engine_context.server_trace_id if self.cloud_engine_context else ""
            config.engine_config = self.engine_config
            if self.cloud_engine_runtime_client:
                return self.cloud_engine_runtime_client
            else:
                if modelType == self.DEF_MODE_TYPE_WEBSOCKET:
                    client = WebSocketCloudEngineClient(config)
                else:
                    client = CloudEngineClient(config)
                client.set_engine_status_listener(self)
                client.init_client()
                return client
        return None

    def create_new_server(self, modelType: str, clientId: str, topic: str) -> Optional[BaseEngineClient]:
        if modelType == self.DEF_MODE_TYPE_MQTT or modelType == self.DEF_MODE_TYPE_WEBSOCKET:
            config = CommunicationConfig()
            config.client_id = clientId
            config.topic = topic
            config.trace_id = str(uuid.uuid4()).replace("-", "")
            config.push_topic = self.KEY_DEVICE_TOPIC
            config.engine_config = self.engine_config

            if self.cloud_engine_server_client:
                return self.cloud_engine_server_client
            else:
                if modelType == self.DEF_MODE_TYPE_WEBSOCKET:
                    client = WebSocketCloudEngineServiceClient(config)
                else:
                    client = CloudEngineServiceClient(config)
                client.set_engine_status_listener(self)
                client.set_health_listener(self)
                client.set_channel_callback(self)
                return client
        return None

    """
    单例模式的 EngineRuntimeEnv 类
    """
    _instance = None  # 类变量，用于存储单例实例

    def __new__(cls, *args, **kwargs):
        """
        重写 __new__ 方法，确保只创建一个实例
        """
        if cls._instance is None:
            # 如果实例不存在，则创建一个新的实例
            cls._instance = super(CloudEngineCore, cls).__new__(cls)
            # 初始化实例属性
            cls._instance.engine_config: CloudEngineConfig = None
            cls._instance.cloud_engine_context: CloudEngineContext = None
            cls._instance.cloud_engine_server_client: BaseEngineClient = None
            cls._instance.cloud_engine_runtime_client: BaseEngineClient = None
            cls._instance.connection_status_listener: RobotConnectionStatusListener = None
            cls._instance.robot_execute_listener: RobotExecuteListener = None
            cls._instance.robot_task_status_listener: RpaTaskStatusCallback = None
            cls._instance.engine_remote_status_callback: EngineRemoteStatusCallback = None
            cls._instance.m_times = 0
            cls._instance.watchdog_thread = None
            cls._instance.running = False
            cls._watch_dog_timer = None
            cls._instance.hash_code = hash(cls._instance)
            cls._instance.mode_type = cls.DEF_MODE_TYPE_MQTT
        return cls._instance

    def _detect_mode_from_config(self, config: CloudEngineConfig) -> str:
        """
        根据配置自动判断通信方式：
        - server_uri 以 ws:// 或 wss:// 开头则使用 WebSocket；
        - 其他情况默认继续使用 MQTT。
        """
        uri = (config.server_uri or "").strip().lower()
        if uri.startswith("ws://") or uri.startswith("wss://"):
            return self.DEF_MODE_TYPE_WEBSOCKET
        return self.DEF_MODE_TYPE_MQTT

    def init_remote_engine(self, config: CloudEngineConfig, callback: RobotConnectionStatusListener) -> bool:
        """
        初始化 remote engine。

        与 init_cloud_engine 类似，但保留为单独入口，便于区分远程执行场景。
        会根据配置自动选择 MQTT 或 WebSocket 作为通信通道。
        """
        return self._init_cloud_engine_internal(config, callback, init_local_automation=False)

    def _init_cloud_engine_internal(
        self,
        config: CloudEngineConfig,
        callback: RobotConnectionStatusListener,
        init_local_automation: bool = True,
    ) -> bool:
        if config is None:
            raise InvalidParameterException("initCloudRpa config is null")

        # 根据 server_uri 判断模式：WebSocket 不需要校验 AKSK，MQTT 需要
        is_websocket = (config.server_uri or "").strip().lower().startswith(("ws://", "wss://"))
        if is_websocket:
            if TextUtils.isEmpty(config.server_uri):
                raise InvalidParameterException("initCloudRpa server_uri is null")
        else:
            if (TextUtils.isEmpty(config.access_key_id) or
                    (TextUtils.isEmpty(config.access_key_secret) and TextUtils.isEmpty(config.access_token)) or
                    TextUtils.isEmpty(config.server_uri)):
                raise InvalidParameterException("initCloudRpa ak sk / ak token is null")

        # 根据配置自动选择 MQTT / WebSocket
        self.mode_type = self._detect_mode_from_config(config)

        system = platform.system()
        if init_local_automation and system == "Windows":
            from auto_engine_client.drivers.automation_impl.automator_client_impl import engine_automator
            engine_automator.init_automator()
        self.cloud_engine_context = CloudEngineContext()
        self.engine_config = config
        self.m_times = 0
        self.connection_status_listener = callback
        init_execute_plugin_config(self)
        sys.path.extend(config.plugin_loader_path)
        if self.cloud_engine_server_client is not None:
            self.cloud_engine_server_client.destroy()
            self.cloud_engine_server_client = None
        token = config.device_token
        if TextUtils.isEmpty(config.device_token):
            token = DeviceUtils.getInstance().getmClientKey()
            if TextUtils.isEmpty(token):
                token = str(uuid.uuid4()).replace("-", "")[:10]

        clientId = self.KEY_SERVER_CLIENT_ID + token
        clientTopic = self.KEY_SERVER_TOPIC + token
        self.engine_config.deviceToken = token
        self.cloud_engine_context.device_token = token
        self.cloud_engine_context.server_topic = clientTopic
        self.cloud_engine_server_client = self.create_new_server(self.mode_type, clientId, clientTopic)
        # MQTT 与 WebSocket 的 Service 端均需初始化：设置扩展调用器并启动客户端
        if isinstance(
            self.cloud_engine_server_client,
            (CloudEngineServiceClient, WebSocketCloudEngineServiceClient),
        ):
            self.cloud_engine_server_client.set_function_ext_invoker(
                self.engine_config.function_invoker_cls_list
            )
            self.cloud_engine_server_client.init_client()

        return True

    def wait_until_shutdown(self):
        """
        在 ClientServer（Service 端）启动后调用，阻塞主线程直到收到退出信号（SIGINT/SIGTERM）或进程退出。
        用于保活主进程，避免主线程结束后解释器关闭。
        """
        _wait_until_shutdown()

    def init_cloud_engine(self, config: CloudEngineConfig, callback: RobotConnectionStatusListener) -> bool:
        """
        初始化 cloud engine（本地模式），依旧保留原始入口。
        内部会根据配置自动选择 MQTT 或 WebSocket 作为通信方式。
        """
        return self._init_cloud_engine_internal(config, callback, init_local_automation=True)

    @func_set_timeout(120)
    def self_check_running_time(self, context: CloudEngineContext):
        if context is None:
            return False
        try:
            if not self.engine_config.is_self_check_off:
                if engine_webdriver.init_webdriver():
                    logger.info('init error')
                    return False
            # step 1 : 建立与runtime的信道
            topic = context.server_topic
            clientTopic = context.client_topic
            cloudRpaClientCommunicationClient = self.create_new_client(self.mode_type, clientTopic, topic)
            self.cloud_engine_runtime_client = cloudRpaClientCommunicationClient
            if self.cloud_engine_server_client:
                self.cloud_engine_server_client.server_trace_id = context.server_trace_id
            self.cloud_engine_context = context
            return True
        except Exception as e:
            print(f"Error: {e}")
            engine_webdriver.stop_webdriver()
            if EngineSupportType.ENGINE_TYPE_WINDOWS_AUTOMATION.value in context.support_engine_type_list:
                from auto_engine_client.drivers.automation_impl.automator_client_impl import engine_automator
                engine_automator.stop_automator()
            return False

    def notify_robot_active(self, device_id):
        class RobotId():
            role = 'robot'
            device_id = ''

        context = RobotId()
        context.device_id = device_id
        model = ActivityRobotModel()
        model.init(context)
        self.cloud_engine_runtime_client.send_command_to_service(model)

    def start_communication_with_cloud(self, context: CloudEngineContext, taskInput: str,
                                       connect_way: EngineSupportConnectType = EngineSupportConnectType.ENGINE_CONNECTED_TYPE_MQTT):
        if self.self_check_running_time(context) is False:
            raise RuntimeError("初始化引擎失败")
        if context is None or self.cloud_engine_runtime_client is None:
            raise RuntimeError("has no CommunicationCloud")
        try:
            system = platform.system()
            if system == "Windows":
                # Windows 系统
                context.support_engine_type_list = [EngineSupportType.ENGINE_TYPE_WEBDRIVER.value,
                                                    EngineSupportType.ENGINE_TYPE_WINDOWS_AUTOMATION.value]
                context.engine_type = EngineSupportType.ENGINE_TYPE_WEBDRIVER.value
            else:
                # 非 Windows 系统
                context.support_engine_type_list = [EngineSupportType.ENGINE_TYPE_WEBDRIVER.value]
                context.engine_type = EngineSupportType.ENGINE_TYPE_WEBDRIVER.value
            context.engine_connect_way = connect_way.value
            # step 1 ：信道构建成功，返回命令字段
            model = RobotReadyModel()
            model.init_model(context)
            model.data.payload = taskInput
            # if mConfig.runPackage is not empty, set it
            # if self.mConfig.runPackage:
            #     models.data["channelPackage"] = self.mConfig.runPackage
            self.cloud_engine_runtime_client.send_command_to_service(model)

            # step 2 开启工作线程 采集数据
        except Exception as e:
            print(f"Error: {e}")
        # try:
        #     self.start_communication_watch_dog()
        # except BaseException as e:
        #     print('watch Dog error timeout')

    def stop_communication_with_cloud(self, context: CloudEngineContext):
        if context is None or self.cloud_engine_runtime_client is None:
            raise RuntimeError("has no CommunicationCloud")

        try:
            deActivityDevicesModel = DeActivityDevicesModel()
            deActivityDevicesModel.init(context)
            print(f"stopCommunicationCloud app {deActivityDevicesModel.to_json()}")
            self.cloud_engine_runtime_client.send_command_to_service(deActivityDevicesModel.to_json())
        except Exception as e:
            print(f"Error: {e}")

    def start_communication_watch_dog(self):
        print("Start communication watchdog")

        def _check_health():
            while True:
                model = RobotCheckHealthModel()
                model.traceId = self.cloud_engine_server_client.server_trace_id
                if self.cloud_engine_runtime_client is not None:
                    self.cloud_engine_runtime_client.send_command_to_service(model)
                time.sleep(10)

        def _schedule_health_check():
            """计划下一次健康检查"""
            if self._watch_dog_timer and self._watch_dog_timer.is_alive():
                self._watch_dog_timer.cancel()  # 取消之前的定时器（如果存在）

            # 创建新定时器，10秒后执行_check_health
            self._watch_dog_timer = threading.Timer(10.0, _check_health)
            self._watch_dog_timer.start()

        watch_dog.start()
        _schedule_health_check()

    def stop_communication_watch_dog(self):
        # 停止通信看门狗
        print("Stopping communication watchdog")
        watch_dog.stop()

    def create_cloud_engine_runtime(self, scriptFileId, engine_status_callback: EngineRemoteStatusCallback):
        if self.mode_type == self.DEF_MODE_TYPE_WEBSOCKET:
            if not WebSocketCommunicationAdapter.get_instance().is_connected():
                print(f"{self.TAG} createCloudRpaRuntime app (WebSocket) not connected {scriptFileId}")
                return
        else:
            if not MqttCommunicationAdapter.get_instance().isConnected():
                print(f"{self.TAG} createCloudRpaRuntime app not connected {scriptFileId}")
                return
        self.engine_remote_status_callback = engine_status_callback
        reportDevicesInfo = ActivityDevicesInfoModel()
        reportDevicesInfo.init(self.cloud_engine_context)

        # activate_engine = ActivityDevicesInfoModel()
        # activate_engine.init(self.cloud_engine_context)
        # self.cloud_engine_context.scriptFileId = scriptFileId
        # reportDevicesInfo.data.scriptField = self.cloud_engine_context.scriptFileId
        if self.engine_config.run_mode and self.engine_config.run_mode != self.cloud_engine_context.run_mode:
            reportDevicesInfo.data.runMode = self.engine_config.run_mode
        self.cloud_engine_server_client.send_command_to_service(reportDevicesInfo)
        # self.cloud_engine_server_client.send_command_to_service(activate_engine)

    def destroy_cloud_engine_runtime(self, context):
        # 解注册逻辑
        logger.info("CloudEngineCore: destroy_cloud_engine_runtime")
        self.cloud_engine_context = None
        if self.cloud_engine_server_client is not None:
            self.cloud_engine_server_client.destroy()
        if self.cloud_engine_runtime_client is not None:
            self.cloud_engine_runtime_client.destroy()
        self.cloud_engine_server_client = None
        self.cloud_engine_runtime_client = None
        self.stop_communication_watch_dog()
        engine_webdriver.stop_webdriver()
        try:
            self.init_cloud_engine(self.engine_config, self)
        except InvalidParameterException as e:
            raise RuntimeError(e)
        if self.mode_type == self.DEF_MODE_TYPE_WEBSOCKET:
            self.cloud_engine_context.isConnected = WebSocketCommunicationAdapter.get_instance().is_connected()
        else:
            self.cloud_engine_context.isConnected = MqttCommunicationAdapter.get_instance().isConnected()
        return True

    def on_channel_heartbeat_rec(self, message: str):
        """
        当通道心跳消息接收时调用
        :param message: 心跳消息
        """
        logger.info("CloudEngineCore:on_channel_heartbeat_rec")
        watch_dog.feed()

    def connect(self, context: CloudEngineContext):
        """
        链接状态变化，与Cloud RPA运行时
        :param context: CloudRpaContext 对象
        """
        logger.info("CloudEngineCore: connect")
        if self.connection_status_listener:
            self.connection_status_listener.connect(self.cloud_engine_context)

    def disconnected(self):
        """
        与服务断开连接，长连接
        """
        logger.info("CloudEngineCore: disconnected")
        if self.connection_status_listener:
            self.connection_status_listener.disconnected()

    def connect_failed(self, exception: str):
        """
        连接失败
        :param exception: 异常信息
        """
        logger.info("CloudEngineCore: connect_failed")
        if self.connection_status_listener:
            self.connection_status_listener.connect_failed(exception)

    def will_done_action(self, proto_json: str):
        """
        需要执行某个动作
        :param proto_json: 动作的 JSON 字符串
        """
        logger.info("CloudEngineCore: will_done_action")
        if self.robot_execute_listener:
            self.robot_execute_listener.will_done_action(proto_json)

    def on_robot_self_check(self):
        """
        开始自检
        """
        logger.info("CloudEngineCore: on_robot_self_check")
        if self.robot_execute_listener:
            self.robot_execute_listener.on_robot_self_check()

    def on_execute_error(self, error_code: int, error_msg: str):
        """
        执行错误
        :param error_code: 错误码
        :param error_msg: 错误信息
        """
        logger.info("CloudEngineCore: on_execute_error")
        if self.robot_execute_listener:
            self.robot_execute_listener.on_execute_error(error_code, error_msg)

    def on_finish_task(self, result: str):
        """
        任务完成时调用
        :param result: 任务结果
        """
        logger.info("CloudEngineCore: on_finish_task")
        if self.robot_task_status_listener:
            self.robot_task_status_listener.on_finish_task(result)

    def on_start_task(self):
        """
        任务开始时调用
        """
        logger.info("CloudEngineCore: on_start_task")

        if self.robot_task_status_listener:
            self.robot_task_status_listener.on_start_task()

    def register_cloud_rpa_complete(self, robot_client_model: RobotClientModel):
        """
        注册 Cloud RPA 完成时调用
        :param robot_client_model: RobotClientModel 对象
        """
        logger.info("CloudEngineCore: register_cloud_rpa_complete")
        self.cloud_engine_context.server_trace_id = robot_client_model.traceId
        self.cloud_engine_context.server_topic = robot_client_model.data.serverTopic
        self.cloud_engine_context.client_topic = robot_client_model.data.clientTopic
        if self.engine_remote_status_callback:
            self.engine_remote_status_callback.register_cloud_rpa_complete(robot_client_model)

    def register_cloud_rpa_failed(self):
        """
        注册 Cloud RPA 失败时调用
        """
        logger.info("CloudEngineCore: register_cloud_rpa_failed")
        if self.engine_remote_status_callback:
            self.engine_remote_status_callback.register_cloud_rpa_failed()

    def on_cloud_process_destroy(self):
        """
        Cloud 进程销毁时调用
        """
        logger.info("CloudEngineCore: on_cloud_process_destroy")
        if self.engine_remote_status_callback:
            self.engine_remote_status_callback.on_cloud_process_destroy()

    def register_task_status_listener(self, callback):
        logger.info("CloudEngineCore: register_task_status_listener")
        self.robot_task_status_listener = callback

    def unregister_task_status_listener(self, callback):
        logger.info("CloudEngineCore: register_task_status_listener")
        if self.robot_task_status_listener:
            self.robot_task_status_listener = None

    def post_cloud_rpa_event(self, event):
        # 检查输入事件是否为空
        if event is None:
            raise BaseException("input event is error")

        # 检查 CloudRpaImpl 和 CloudRpaContext 是否已初始化
        if self.cloud_engine_runtime_client is not None:
            # 提交任务到线程池
            self.cloud_engine_runtime_client.send_command_to_service(event)
            return True
        else:
            raise BaseException("please re init cloud rpa engine")

    def query_cloud_rpa_context(self, context_key):
        data = {
            "viewId": "context_query",
            "context_key": context_key
        }
        action_event = ActionEventModel()
        action_event.data.params = data
        action_event.data.methodName = DEF_QUERY_CONTEXT_METHOD
        if self.cloud_engine_runtime_client is not None:
            # 提交任务到线程池
            self.cloud_engine_runtime_client.send_command_to_service(action_event)
            return True
        else:
            raise BaseException("please re init cloud rpa engine")

    def assignment_context_reversal_callback(self, context_key, context_value):
        data = {
            "viewId": "context_query",
            "context_key": context_key,
            "context_value": context_value
        }
        action_event = ActionEventModel()
        action_event.data.params = data
        action_event.data.methodName = DEF_ASSIGNMENT_CONTEXT_METHOD
        if self.cloud_engine_runtime_client is not None:
            # 提交任务到线程池
            self.cloud_engine_runtime_client.send_command_to_service(action_event)
            return True
        else:
            raise BaseException("please re init cloud rpa engine")

    def sync_context_to_remote(self, context_dict):

        if self.cloud_engine_runtime_client is not None:
            data = {
                "viewId": "context_query",
                "context": self.cloud_engine_runtime_client.exchange_context_to_remote(context_dict),
            }
            action_event = ActionEventModel()
            action_event.data.params = data
            action_event.data.methodName = DEF_SYNC_CONTEXT_METHOD
            # 提交任务到线程池
            self.cloud_engine_runtime_client.send_command_to_service(action_event)
            return True
        else:
            raise BaseException("please re init cloud rpa engine")


if __name__ == '__main__':
    from app_configs import *
    import app_configs
    cloud_engine_cfg = CloudEngineConfig()
    cloud_engine_cfg.access_key_id = access_key_id
    cloud_engine_cfg.access_key_secret = access_key_secret
    cloud_engine_cfg.bucket_name = bucket_name
    cloud_engine_cfg.device_token = app_configs.targetId
    cloud_engine_cfg.function_invoker_cls_list = []
    cloud_engine_cfg.instance_id = "mqtt-cn-20p367zc805"
    cloud_engine_cfg.is_self_check_off = False
    cloud_engine_cfg.oss_endpoint = oss_endpoint
    cloud_engine_cfg.region_id = region_id
    cloud_engine_cfg.rpc_share_key = rpc_share_key
    cloud_engine_cfg.run_mode = 'LOCAL'
    cloud_engine_cfg.server_uri = "mqtt-cn-20p367zc805.mqtt.aliyuncs.com"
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
    engine_core.wait_until_shutdown()
