# -*- coding:utf-8 -*-
# Time:1/20/25 AM11:22
# Author:秋田
# FileName:cloud_engine_client.py
# SoftWare:PyCharm
import json
from concurrent.futures import ThreadPoolExecutor
from enum import Enum
from threading import Lock

from desktop_client.clients.base_engine_client import BaseEngineClient
from desktop_client.cloud_engine_context import logger
from desktop_client.communications.base_comm_adapter import CommunicationConfig
from desktop_client.communications.mqtt_comm_adapter import MqttCommunicationAdapter
from desktop_client.communications.websocket_comm_adapter import WebSocketCommunicationAdapter
from desktop_client.communications.observables.comm_observatble import CommunicationListener
from desktop_client.error.target_not_found_error import TargetNotFoundError
from desktop_client.execute.execute_script_mode import execute_script_model, OcrSelectorModel, Rect
from desktop_client.models.call_auto_method_model import CallAutoMethodModel
from desktop_client.models.run_automator_script_model import RunAutoScriptModel
from desktop_client.models.run_windows_script_model import RunWindowScriptModel
from engine_bridge.cloud_bridge import NormalResponse
from engine_bridge.cloud_bridge.data_cast import native_data_to_remote
from desktop_client.models import BaseProtoModel

from desktop_client.models.call_method_model import CallMethodModel
from desktop_client.models.native_function_model import NativeFunctionModel
from desktop_client.models.run_script_model import RunScriptModel
from desktop_client.models.upload_proto_model import UploadProtoModel
from desktop_client.runtime.limited_size_dict import LimitedSizeDict
from desktop_client.clients.engine_manager import EngineManager, EngineType


class CloudEngineClientListener(CommunicationListener):
    """
    定义 MQTT 通信监听器的接口。
    """

    def __init__(self, topic, engine_client: BaseEngineClient):
        self.topic = topic
        self.engine_client = engine_client

    def connect_complete(self, reconnect: bool, server_uri: str) -> None:
        """
        连接完成时的回调。

        :param reconnect: 是否重新连接。
        :param server_uri: 服务器 URI。
        """
        logger.info('CloudEngineClientListener connect_complete')
        if self.engine_client:
            self.engine_client.connect_complete(reconnect, server_uri)
        pass

    def connection_lost(self, cause: Exception) -> None:
        """
        连接丢失时的回调。

        :param cause: 连接丢失的原因。
        """
        logger.info('connect_lost')
        if self.engine_client:
            self.engine_client.connection_lost(cause)

    def connect_failed(self, exception: Exception) -> None:
        """
        连接失败时的回调。

        :param exception: 连接失败的异常。
        """
        logger.info('connect_failed')
        if self.engine_client:
            self.engine_client.connect_failed(exception)

    def message_arrived(self, topic, message) -> None:
        """
        收到消息时的回调。

        :param topic: 消息的主题。
        :param message: 消息内容。
        """
        logger.info('connect_array')
        if self.engine_client:
            self.engine_client.message_arrived(topic, message)
        pass

    def delivery_complete(self, token) -> None:
        """
        消息传递完成时的回调。

        :param token: 传递令牌。
        """
        logger.info('delivery_complete')
        if self.engine_client:
            self.engine_client.delivery_complete(token)

        pass

    def get_current_topic(self) -> str:
        """
        获取当前订阅的主题。

        :return: 当前订阅的主题。
        """
        return self.topic


mExecutorService = ThreadPoolExecutor()


class FunctionAction(Enum):
    INVOKE_NATIVE_METHOD = "invokeNativeMethod"
    RUN_SCRIPT = "runScript"
    CALL_METHOD = "callMethod"
    RUN_AUTO_SCRIPT = "runAutoScript"
    RUN_WIN_SCRIPT = "runWinScript"
    CALL_AUTO_METHOD = "callAutoMethod"


class CloudEngineClient(BaseEngineClient):
    client_comm = None

    def __init__(self, config: CommunicationConfig):
        super().__init__(config)
        self.mqtt_client = None
        self.topic = config.topic
        self.push_topic = config.push_topic
        self.cloud_engine_listener = None
        self.normal_data_case = (
            # 定义 DEF_DATA_CAST_MAP 字典
            int,
            float,
            str,
            bool,

            # 复合数据类型
            list,
            tuple,
            dict,
            set,
        )
        self.function_invokers = []
        self.limited_proto_dict = LimitedSizeDict(maxlen=1000)
        self.limited_object_dict = LimitedSizeDict(maxlen=10000)
        self.lock = Lock()
        self.engine_manager = EngineManager.get_instance()

    def _convert_with_object_cache(self, value):
        with self.limited_object_dict.borrow_builtin_dict() as cache_dict:
            return native_data_to_remote(object_value=value, data_cached=cache_dict)

    def init_client(self):
        # todo make mqtt client
        if MqttCommunicationAdapter.get_instance().isConnected() is False:
            raise RuntimeError('错误创建管道')
        self.client_comm = MqttCommunicationAdapter.get_instance()
        self.limited_proto_dict.clear()
        self.limited_object_dict.clear()
        self.cloud_engine_listener = CloudEngineClientListener(self.topic, self)
        MqttCommunicationAdapter.get_instance().register_listener(self.cloud_engine_listener)
        MqttCommunicationAdapter.get_instance().add_subscribe_to_topic(self.push_topic)

    def exchange_context_to_remote(self, context: dict):
        """
        发送 context 进行转化
        :param base_proto:
        :return:
        """
        return self._convert_with_object_cache(context)

    def send_command_to_service(self, base_proto: BaseProtoModel):
        '''
        发送 cmd 到云端
        :param base_proto:
        :return:
        '''
        if base_proto is None or hasattr(base_proto, 'serverTraceId') == False:
            return
        base_proto.serverTraceId = self.server_trace_id
        MqttCommunicationAdapter.get_instance().publish_message(from_client=self.topic, to_client=self.push_topic,
                                                                proto_model=base_proto)

    def send_file_to_service(self, file_name, file_path):
        '''
        发送 文件到云端
        :param file_name:
        :param file_path:
        :return:
        '''
        MqttCommunicationAdapter.get_instance().send_file_to_service(file_name, file_path)

    def destroy(self):
        '''
        销毁客户端对象
        :return:
        '''
        logger.info('cloud engine client destroy')
        self.limited_proto_dict.clear()
        self.callback = None
        MqttCommunicationAdapter.get_instance().unregister_listener(self.cloud_engine_listener)

    def message_arrived(self, topic, message):
        '''
        收到消息
        :param topic:
        :param message:
        :return:
        '''
        topic = message.topic
        body = message.payload.decode('utf-8')
        logger.debug(f"CloudEngineClient messageArrived topic: {topic} message: {body}")
        if len(self.limited_proto_dict) == 1:
            if self.callback:
                self.callback.on_start_task()
        model = BaseProtoModel.from_json(body)
        action_key = model.actionId
        with self.lock:
            if not action_key:
                action_key = str(model.timestamp)
            if action_key in self.limited_proto_dict.keys():
                return
            self.limited_proto_dict.update({action_key: message})
        if model.action == "finishScript":
            finish_task_model = json.loads(body)
            upload_proto_model = UploadProtoModel()
            upload_proto_model.actionId = finish_task_model.get("actionId")
            self.send_command_to_service(upload_proto_model)
            if self.callback:
                mExecutorService.submit(lambda: self.callback.on_finish_task(finish_task_model.get("data")))
        else:
            flowable_data = {
                "action": model.action,
                "data": body
            }
            mExecutorService.submit(lambda: self.do_flow_data(flowable_data))

    def do_flow_data(self, flowable_data):
        self.process_flow_data(flowData=flowable_data)

    def process_flow_data(self, flowData):
        run_script_model = None
        if flowData['action'] == FunctionAction.RUN_SCRIPT.value:
            run_script_model = RunScriptModel.from_json(flowData['data'])
        elif flowData['action'] == FunctionAction.CALL_METHOD.value:
            run_script_model = CallMethodModel.from_json(flowData['data'])
        elif flowData['action'] == FunctionAction.RUN_AUTO_SCRIPT.value:
            run_script_model = RunAutoScriptModel.from_json(flowData['data'])
        elif flowData['action'] == FunctionAction.CALL_AUTO_METHOD.value:
            run_script_model = CallAutoMethodModel.from_json(flowData['data'])
        elif flowData['action'] == FunctionAction.INVOKE_NATIVE_METHOD.value:
            run_script_model = NativeFunctionModel.from_json(flowData['data'])
        elif flowData['action'] == FunctionAction.RUN_WIN_SCRIPT.value:
            run_script_model = RunWindowScriptModel.from_json(flowData['data'])
        if run_script_model is None:
            return
        future_task = mExecutorService.submit(lambda: self.handle_run_script(run_script_model, flowData))
        try:
            if run_script_model.timeout < 60:
                run_script_model.timeout = 60
            future_task.result(timeout=60)
        except (TimeoutError, Exception) as e:
            upload_proto_model = self.create_upload_proto_model(run_script_model)
            upload_proto_model.data.response.code = -1
            upload_proto_model.data.response.message = "function timeout"
            self.send_command_to_service(upload_proto_model)

    def create_upload_proto_model(self, run_script_model: BaseProtoModel):
        upload_proto_model = UploadProtoModel()
        upload_proto_model.actionId = run_script_model.actionId
        upload_proto_model.serverTraceId = run_script_model.serverTraceId
        upload_proto_model.traceId = run_script_model.traceId
        return upload_proto_model

    def handle_run_script(self, run_script_model, flowData):
        if flowData is None:
            return ""
        from desktop_client.enums.run_error_code import CloudEngineDefine
        logger.info(f"FlowableOnSubscribe will done {run_script_model.data.method}")
        result = ''
        upload_proto_model = self.create_upload_proto_model(run_script_model)
        try:
            with self.limited_object_dict.borrow_builtin_dict() as cache_dict:
                result = execute_script_model.handler_model(run_script_model, cache_dict)
            if isinstance(result, self.normal_data_case):
                remote_result = self._convert_with_object_cache(result)
                upload_proto_model.data.response = NormalResponse(0, 'done', remote_result)
            elif isinstance(result, NormalResponse):
                if result.code == CloudEngineDefine.ERROR_METHOD_HAS_DOING:
                    return ""
            elif isinstance(result, TargetNotFoundError):
                upload_proto_model.data.response = NormalResponse(-1, str(result.message),
                                                                  self._convert_with_object_cache(str(result)))
            elif isinstance(result, Exception):
                upload_proto_model.data.response = NormalResponse(-1, str(result),
                                                                  self._convert_with_object_cache(str(result)))
            elif isinstance(result, BaseException):
                upload_proto_model.data.response = NormalResponse(-1, str(result),
                                                                  self._convert_with_object_cache(str(result)))
            elif result is not None:
                result_point = str(hash(result))
                self.limited_object_dict[result_point] = result
                upload_proto_model.data.response = NormalResponse(0, "done", self._convert_with_object_cache(result))
            else:
                upload_proto_model.data.response = NormalResponse()
        except BaseException as e:
            upload_proto_model.data.response = NormalResponse(-1, 'error', self._convert_with_object_cache(str(e)))
        self.send_command_to_service(upload_proto_model)
        return ""


class WebSocketCloudEngineClient(BaseEngineClient):
    """
    使用 WebSocket 通道的 CloudEngineClient 实现。
    """

    client_comm = None

    def __init__(self, config: CommunicationConfig):
        super().__init__(config)
        self.ws_client = None
        self.topic = config.topic
        self.push_topic = config.push_topic
        self.cloud_engine_listener = None
        self.normal_data_case = (
            int,
            float,
            str,
            bool,
            list,
            tuple,
            dict,
            set,
        )
        self.function_invokers = []
        self.limited_proto_dict = LimitedSizeDict(maxlen=1000)
        self.limited_object_dict = LimitedSizeDict(maxlen=10000)
        self.lock = Lock()
        self.engine_manager = EngineManager.get_instance()

    def _convert_with_object_cache(self, value):
        with self.limited_object_dict.borrow_builtin_dict() as cache_dict:
            return native_data_to_remote(object_value=value, data_cached=cache_dict)

    def init_client(self):
        # WebSocket server 由服务端适配器负责创建，这里只需注册监听
        if not WebSocketCommunicationAdapter.get_instance().is_connected():
            raise RuntimeError("WebSocket 通道未连接，无法创建 runtime client")
        self.client_comm = WebSocketCommunicationAdapter.get_instance()
        self.limited_proto_dict.clear()
        self.limited_object_dict.clear()
        self.cloud_engine_listener = CloudEngineClientListener(self.topic, self)
        WebSocketCommunicationAdapter.get_instance().register_listener(self.cloud_engine_listener)
        # WebSocket 模式下，推送目标使用 client_id 语义，这里仍沿用 push_topic 作为对端标识

    def exchange_context_to_remote(self, context: dict):
        return self._convert_with_object_cache(context)

    def send_command_to_service(self, base_proto: BaseProtoModel):
        if base_proto is None or hasattr(base_proto, "serverTraceId") is False:
            return
        base_proto.serverTraceId = self.server_trace_id
        WebSocketCommunicationAdapter.get_instance().publish_message(
            from_client=self.topic,
            to_client=self.push_topic,
            proto_model=base_proto,
        )

    def send_file_to_service(self, file_name, file_path):
        # 当前 WebSocket 适配器尚未实现文件上传，可根据需要扩展为二进制帧发送
        WebSocketCommunicationAdapter.get_instance().send_file_to_service(file_name, file_path)

    def destroy(self):
        logger.info("websocket cloud engine client destroy")
        self.limited_proto_dict.clear()
        self.callback = None
        WebSocketCommunicationAdapter.get_instance().unregister_listener(self.cloud_engine_listener)

    def message_arrived(self, topic, message):
        """
        WebSocket 版本的消息处理：payload 可能已是 str，因此先做兼容处理后复用与 MQTT 相同的逻辑。
        """
        body_raw = message.payload
        if isinstance(body_raw, bytes):
            body = body_raw.decode("utf-8")
        else:
            body = str(body_raw)

        topic = message.topic
        logger.debug(f"WebSocketCloudEngineClient messageArrived topic: {topic} message: {body}")
        if len(self.limited_proto_dict) == 1:
            if self.callback:
                self.callback.on_start_task()
        model = BaseProtoModel.from_json(body)
        action_key = model.actionId
        with self.lock:
            if not action_key:
                action_key = str(model.timestamp)
            if action_key in self.limited_proto_dict.keys():
                return
            self.limited_proto_dict.update({action_key: message})
        if model.action == "finishScript":
            finish_task_model = json.loads(body)
            upload_proto_model = UploadProtoModel()
            upload_proto_model.actionId = finish_task_model.get("actionId")
            self.send_command_to_service(upload_proto_model)
            if self.callback:
                mExecutorService.submit(lambda: self.callback.on_finish_task(finish_task_model.get("data")))
        else:
            flowable_data = {
                "action": model.action,
                "data": body,
            }
            mExecutorService.submit(lambda: self.do_flow_data(flowable_data))

    def do_flow_data(self, flowable_data):
        self.process_flow_data(flowData=flowable_data)

    def process_flow_data(self, flowData):
        # 直接复用 MQTT 客户端的处理逻辑
        run_script_model = None
        if flowData["action"] == FunctionAction.RUN_SCRIPT.value:
            run_script_model = RunScriptModel.from_json(flowData["data"])
        elif flowData["action"] == FunctionAction.CALL_METHOD.value:
            run_script_model = CallMethodModel.from_json(flowData["data"])
        elif flowData["action"] == FunctionAction.RUN_AUTO_SCRIPT.value:
            run_script_model = RunAutoScriptModel.from_json(flowData["data"])
        elif flowData["action"] == FunctionAction.CALL_AUTO_METHOD.value:
            run_script_model = CallAutoMethodModel.from_json(flowData["data"])
        elif flowData["action"] == FunctionAction.INVOKE_NATIVE_METHOD.value:
            run_script_model = NativeFunctionModel.from_json(flowData["data"])
        elif flowData["action"] == FunctionAction.RUN_WIN_SCRIPT.value:
            run_script_model = RunWindowScriptModel.from_json(flowData["data"])
        if run_script_model is None:
            return
        future_task = mExecutorService.submit(lambda: self.handle_run_script(run_script_model, flowData))
        try:
            if run_script_model.timeout < 60:
                run_script_model.timeout = 60
            future_task.result(timeout=60)
        except (TimeoutError, Exception) as e:
            upload_proto_model = self.create_upload_proto_model(run_script_model)
            upload_proto_model.data.response.code = -1
            upload_proto_model.data.response.message = "function timeout"
            self.send_command_to_service(upload_proto_model)
    
    def set_engine(self, engine_type: str) -> bool:
        """
        设置当前使用的引擎
        
        :param engine_type: 引擎类型，'webdriver' 或 'automator'
        :return: 是否设置成功
        """
        if engine_type.lower() == 'webdriver':
            return self.engine_manager.set_engine(EngineType.WEBDRIVER)
        elif engine_type.lower() == 'automator':
            return self.engine_manager.set_engine(EngineType.AUTOMATOR)
        else:
            logger.error(f"不支持的引擎类型: {engine_type}")
            return False
    
    def get_engine_type(self) -> str:
        """
        获取当前引擎类型
        
        :return: 当前引擎类型字符串 ('webdriver' 或 'automator')
        """
        return self.engine_manager.get_engine_type().value
    
    def get_current_engine(self) -> object:
        """
        获取当前执行引擎实例
        
        :return: 当前引擎实例
        """
        engine = self.engine_manager.get_current_engine()
        if engine is None:
            raise RuntimeError("当前没有可用的引擎实例")
        return engine


if __name__ == '__main__':
    rect = Rect(1, 2, 3, 45)
    ocr_model = OcrSelectorModel(text='text', rect=rect)

    print(ocr_model.__dict__)
