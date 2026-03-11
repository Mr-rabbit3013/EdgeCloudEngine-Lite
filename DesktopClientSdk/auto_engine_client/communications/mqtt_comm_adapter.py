# -*- coding:utf-8 -*-
# Time:1/20/25 AM11:24
# Author:秋田
# FileName:mqtt_comm_adapter.py
# SoftWare:PyCharm
import base64
import hmac
import json
import logging
import threading
from hashlib import sha1

import oss2
from paho.mqtt import client as mqtt
from paho.mqtt.client import MQTT_LOG_INFO, MQTT_LOG_NOTICE, MQTT_LOG_WARNING, MQTT_LOG_ERR, MQTT_LOG_DEBUG, Client

from auto_engine_client.cloud_engine_config import CloudEngineConfig
from auto_engine_client.cloud_engine_context import logger
from auto_engine_client.communications.base_comm_adapter import BaseCommAdapter, CommunicationConfig
from auto_engine_client.communications.observables.comm_observatble import ExtendedObservable, CommunicationListener
from auto_engine_client.models.activity_devicesInfo_model import ActivityDevicesInfoModel
from auto_engine_client.models import BaseProtoModel

from auto_engine_client.runtime.limited_size_dict import LimitedSizeDict
from auto_engine_client.utils.rpc_sign_utils import sign
from engine_bridge.cloud_bridge.data_cast import CustomJSONEncoder


def on_failure(self, async_action_token, exception):
    logging.debug(f"{self.TAG} connect onFailure", exc_info=True)
    logging.debug(f"{self.TAG} initMqttClient encode 6")


def on_log(client, userdata, level, buf):
    if level == MQTT_LOG_INFO:
        head = 'INFO'
    elif level == MQTT_LOG_NOTICE:
        head = 'NOTICE'
    elif level == MQTT_LOG_WARNING:
        head = 'WARN'
    elif level == MQTT_LOG_ERR:
        head = 'ERR'
    elif level == MQTT_LOG_DEBUG:
        head = 'DEBUG'
    else:
        head = level
    # logger.info('%s: %s' % (head, buf))


# 连接标志
is_reconnect = False


def on_connect(client, userdata, flags, rc):
    global is_reconnect
    if rc == 0:
        if is_reconnect:
            logger.debug("Reconnected to MQTT Broker!")
            return
        else:
            logger.debug("Connected to MQTT Broker!")
        is_reconnect = False  # 重置标志
    else:
        logger.error(f"Failed to connect, return code {rc}")
    logger.info('Connected with result code ' + str(rc))
    MqttCommunicationAdapter.get_instance().mqtt_callback_extended_observable.connect_complete(is_reconnect)


def on_disconnect(client, userdata, rc):
    global is_reconnect
    if rc != 0:
        is_reconnect = True  # 设置重连标志
    try:
        MqttCommunicationAdapter.get_instance().mqtt_callback_extended_observable.connect_failed()
    except Exception as e:
        print(e)


def on_message(client, userdata, msg):
    logger.info(msg.topic + ' ' + str(msg.payload))
    MqttCommunicationAdapter.get_instance().mqtt_callback_extended_observable.message_arrived(msg.topic, message=msg)


# 回调函数 - 当消息发布成功时调用
def on_publish(client, userdata, mid):
    logger.info(f"Message published successfully: {mid}")


# 回调函数 - 当消息发布失败时调用
def on_publish_fail(client, userdata, mid):
    logger.info(f"Message publish failed: {mid}")


class MqttCommunicationAdapter(BaseCommAdapter):
    _instance = None

    def __new__(cls, *args, **kwargs):
        if not cls._instance:
            cls._instance = super().__new__(cls, *args, **kwargs)
        return cls._instance

    @classmethod
    def get_instance(cls):
        if not cls._instance:
            cls._instance = cls()
        return cls._instance

    def __init__(self):
        super().__init__()
        if not hasattr(self, "_initialized"):
            self._initialized = True
            print("MqttCommunicationAdapter 初始化完成")
        self.client: Client = None
        self.oss_service = None
        self.profile = None
        self.TAG = "MqttCommunicationAdapter"
        self.DEF_MQTT_POST_DELAY = 1000  # 假设这是你的延迟时间
        self.config = None
        self.cached_map = LimitedSizeDict()
        self.topic = ''
        self.client_id = ''
        self.topics = []
        self.mqtt_callback_extended_observable = ExtendedObservable()

    @classmethod
    def create_client(cls, config: CommunicationConfig):
        if cls._instance is None:
            cls._instance = MqttCommunicationAdapter()
        if cls._instance.client is None:
            cls._instance.init(config)
        return cls._instance

    def init(self, comm_config: CommunicationConfig):
        logging.info(f"{self.TAG} initMqttClient")
        self.config = comm_config.engine_config
        client_id = comm_config.client_id
        client = mqtt.Client(client_id, protocol=mqtt.MQTTv311, clean_session=True)
        client.on_log = on_log
        client.on_connect = on_connect
        client.on_disconnect = on_disconnect
        client.on_message = on_message

        if self.config.access_key_secret:
            # Signature 方式
            logging.info(f"{self.TAG} initMqttClient encode 2")
            access_key = self.config.access_key_id
            instance_id = self.config.instance_id
            access_secret_key = self.config.access_key_secret
            userName = 'Signature' + '|' + access_key + '|' + instance_id
            password = base64.b64encode(
                hmac.new(access_secret_key.encode(), client_id.encode(), sha1).digest()).decode()
            client.username_pw_set(userName, password)
            # 阿里云账号AccessKey拥有所有API的访问权限，风险很高。强烈建议您创建并使用RAM账号进行API访问或日常运维，请登录RAM控制台创建RAM账号。
            auth = oss2.Auth(self.config.access_key_id, self.config.access_key_secret)
            # Endpoint以杭州为例，其它Region请按实际情况填写。
            self.oss_service = oss2.Bucket(auth, self.config.oss_endpoint, self.config.bucket_name)
        elif self.config.access_token:
            userName = f"Token|{self.config.access_key_id}|{self.config.instance_id}"
            password = f"RW|{self.config.access_token}"
            client.username_pw_set(userName, password)
            auth = oss2.StsAuth(self.config.access_key_id, self.config.oss_access_key_secret,
                                self.config.oss_access_token)
            self.oss_service = oss2.Bucket(auth, self.config.oss_endpoint, self.config.bucket_name)
            logging.info(f"{self.TAG} initMqttClient encode 3")
        else:
            logging.error('参数异常')
        self.client = client
        try:
            # ssl设置，并且port=8883
            # client.tls_set(ca_certs=None, certfile=None, keyfile=None, cert_reqs=ssl.CERT_REQUIRED,
            #                tls_version=ssl.PROTOCOL_TLS, ciphers=None)
            client._reconnect_on_failure = True
            client.connect(self.config.server_uri, 1883, 600)
            client.loop_forever()
            logging.info(f"{self.TAG} initMqttClient encode 4")
        except Exception as e:
            logging.error(f"{self.TAG} connect exception", exc_info=True)
        finally:
            logging.info(f"{self.TAG} initMqttClient connect finish")

        logging.info(f"{self.TAG} initMqttClient finish")

    def register_listener(self, listener: CommunicationListener):
        self.mqtt_callback_extended_observable.add_observer(listener)

    def unregister_listener(self, listener: CommunicationListener):
        self.mqtt_callback_extended_observable.remove_observer(listener)

    def send_file_to_service(self, file_name, bytes_data):
        if bytes_data is None:
            return ""
        # TODO: Implement the method
        pass

    def rev_file_from_servers(self, file_name):
        if not file_name:
            return None
        # TODO: Implement the method
        pass

    def publish_message(self, from_client, to_client, proto_model):
        if proto_model is None:
            return
        self.__run_publish_message(from_client, to_client, proto_model)

    def __run_publish_message(self, from_client, client_id, proto_model):
        """
        实际执行消息发布的逻辑。
        """
        if not isinstance(proto_model, BaseProtoModel):
            return

        proto_model.from_topic = from_client
        # 将 proto_model 转换为 JSON 字符串

        message = json.dumps(proto_model, cls=CustomJSONEncoder)
        trace_id = proto_model.traceId

        # 签名消息
        signed_message = sign(key=self.config.rpc_share_key, message_bytes=message.encode('utf-8'))

        # 检查消息大小是否超过限制
        max_message_size = 80 * 1024  # 假设单个消息的最大大小为 100 KB
        if len(signed_message) > max_message_size:
            self.__publish_large_message(client_id, trace_id, signed_message, max_message_size)
        else:
            self.__publish_single_message(client_id, trace_id, signed_message)

    def __publish_single_message(self, client_id, trace_id, message):
        """
        发布单个消息。
        """
        logger.info(f'Publish single message to client_id {client_id}, json: {message}')
        self.cached_map.update({trace_id: message})
        result, mid = self.client.publish(client_id, message, qos=1)

        # 检查发布结果
        if result == mqtt.MQTT_ERR_SUCCESS:
            print(f"Message sent with mid: {mid}")
            self.cached_map.pop(trace_id)
        else:
            print(f"Message send failed, result: {result}")

    def __publish_large_message(self, client_id, trace_id, message, max_message_size):
        """
        分段发布大消息。
        """
        # 分割消息
        chunks = self.__split_message(message, max_message_size)
        total_chunks = len(chunks)

        logger.info(f'Publish large message to client_id {client_id}, total chunks: {total_chunks}')

        # 发布每个分块
        for i, chunk in enumerate(chunks):
            chunk_topic = f"{client_id}/chunk/{trace_id}/{i}/{total_chunks}"
            logger.info(f'Publishing chunk {i + 1}/{total_chunks} to topic: {chunk_topic}')
            result, mid = self.client.publish(chunk_topic, chunk, qos=1)

            # 检查发布结果
            if result != mqtt.MQTT_ERR_SUCCESS:
                print(f"Chunk {i + 1} send failed, result: {result}")
                return

        print(f"All chunks sent successfully for trace_id: {trace_id}")

    def __split_message(self, message, chunk_size):
        """
        将消息分割成固定大小的小块。
        """
        return [message[i:i + chunk_size] for i in range(0, len(message), chunk_size)]

    def remove_subscribe_to_topic(self, topic):
        if not topic:
            logging.error(f"{self.TAG} removeSubscribeToTopic exception")
            return
        logging.error(f"{self.TAG} removeSubscribeToTopic {topic}")
        try:
            self.topics.remove(topic)
            self.client.unsubscribe(topic)
        except Exception as ex:
            logging.error(f"{self.TAG} unsubscribe exception", exc_info=True)

    def on_unsubscribe_success(self, async_action_token):
        logging.debug(f"{self.TAG} unsubscribe success topic {self.topic}")

    def on_unsubscribe_failure(self, async_action_token, exception):
        logging.error(f"{self.TAG} unsubscribe failed topic {self.topic} exception: {exception}", exc_info=True)

    def add_subscribe_to_topic(self, topic):
        if not topic:
            logging.error(f"{self.TAG} addSubscribeToTopic exception")
            return
        logging.error(f"{self.TAG} addSubscribeToTopic {topic}")
        try:
            self.topics.append(topic)
            for topic_temp in self.topics:
                self.client.subscribe(topic_temp)
        except Exception as ex:
            logging.error(f"{self.TAG} subscribe exception {ex}", exc_info=True)

    def on_subscribe_success(self, async_action_token):
        logging.debug(f"{self.TAG} subscribe success topic {self.topic}")

    def on_subscribe_failure(self, async_action_token, exception):
        logging.error(f"{self.TAG} subscribe failed topic {self.topic} exception: {exception}", exc_info=True)

    def isConnected(self):
        return self.client.is_connected()


def create_adapter(name, comm_config):
    class MqttListener:
        """
        定义 MQTT 通信监听器的接口。
        """

        def connect_complete(self, reconnect: bool, server_uri: str) -> None:
            """
            连接完成时的回调。

            :param reconnect: 是否重新连接。
            :param server_uri: 服务器 URI。
            """
            if reconnect:
                return
            logger.info('connect_complete' + str(reconnect))
            activity_devices_info = ActivityDevicesInfoModel()
            device_info = ActivityDevicesInfoModel.RobotDeviceInfo()
            activity_devices_info.data = {}
            device_info.deviceToken = 'helloGenesis1'
            device_info.screenWidth = '1280'
            device_info.screenHeight = '720'
            device_info.deviceId = 'helloGenesis'
            device_info.imei = 'helloGenesisImei'
            device_info.imsi = 'helloGenesisImsi'
            device_info.netType = ''
            device_info.osType = "pc"
            device_info.osVersion = '12'
            device_info.ipAddr = "192.168.0.1"  # device_info.getNetIp()
            device_info.runMode = "LOCAL"  # 假设 BuildConfig.RUN_MODE 为 "DEBUG"
            device_info.scriptField = ""
            activity_devices_info.data = device_info
            MqttCommunicationAdapter.get_instance().publish_message('TP_CHAT_RPA_DEVICE', activity_devices_info)
            pass

        def connection_lost(self, cause: Exception) -> None:
            """
            连接丢失时的回调。

            :param cause: 连接丢失的原因。
            """
            logger.info('connect_lost')
            pass

        def connect_failed(self, exception: Exception) -> None:
            """
            连接失败时的回调。

            :param exception: 连接失败的异常。
            """
            logger.info('connect_failed')
            pass

        def message_arrived(self, topic: str, message: str) -> None:
            """
            收到消息时的回调。

            :param topic: 消息的主题。
            :param message: 消息内容。
            """
            logger.info('connect_array')
            pass

        def delivery_complete(self, token) -> None:
            """
            消息传递完成时的回调。

            :param token: 传递令牌。
            """
            pass

        def get_current_topic(self) -> str:
            """
            获取当前订阅的主题。

            :return: 当前订阅的主题。
            """
            return comm_config.topic

    MqttCommunicationAdapter.get_instance().register_listener(MqttListener())
    MqttCommunicationAdapter.create_client(comm_config)


if __name__ == '__main__':
    cloud_engine_cfg = CloudEngineConfig()
    from app_configs import *

    cloud_engine_cfg.access_key_id = access_key_id
    cloud_engine_cfg.access_key_secret = access_key_secret
    cloud_engine_cfg.bucket_name = bucket_name
    cloud_engine_cfg.device_token = "Bzgx1CiP8p"
    cloud_engine_cfg.function_invoker_cls_list = ["com.mybank.android.phone.common.utils.SpmUtils",
                                                  "com.mybank.android.bankstatement.utils.Logger",
                                                  "com.mybank.android.bankstatement.widget.DialogUtilsWidget",
                                                  "com.mybank.android.bankstatement.widget.comdialog",
                                                  "com.mybank.android.bankstatement.widget",
                                                  "com.mybank.android.bankstatement.utils.Utils", "com.mybank.android",
                                                  "com.caimi.android", "com.dynames", "java.io.File"]
    cloud_engine_cfg.instance_id = instance_id
    cloud_engine_cfg.is_self_check_off = is_self_check_off
    cloud_engine_cfg.oss_endpoint = oss_endpoint
    cloud_engine_cfg.region_id = region_id
    cloud_engine_cfg.rpc_share_key = rpc_share_key
    cloud_engine_cfg.run_mode = 'LOCAL'
    cloud_engine_cfg.server_uri = "mqtt-cn-20p367zc805.mqtt.aliyuncs.com"
    cloud_engine_cfg.verify_sign_enable = False

    comm_config = CommunicationConfig()
    comm_config.client_id = 'GID_CHAT_RPA_TASK_CMD@@@Bzgx1CiP8p'

    comm_config.engine_config = cloud_engine_cfg
    comm_config.push_topic = 'TP_CHAT_RPA_DEVICE'
    comm_config.topic = "TP_CHAT_RPA_DEVICE/p2p/GID_CHAT_RPA_TASK_CMD@@@Bzgx1CiP8p"
    comm_config.trace_id = '112314412'
    comm_config.service_trace_id = '123129991'
    thread = threading.Thread(target=create_adapter, args=("Thread-1", comm_config))
    # 启动线程
    thread.start()

    logger.info('hello')
