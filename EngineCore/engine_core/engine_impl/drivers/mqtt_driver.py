# -*- coding:utf-8 -*-
# Time:2024/7/29 16:39
# Author:秋田
# FileName:mqtt_driver.py
# SoftWare:PyCharm

# Topic， 其中第一级父级 Topic 需要从控制台创建

import base64
import hmac
import json
import os
import sys
from hashlib import sha1

from paho.mqtt import client as mqtt
from paho.mqtt.client import Client

from engine_bridge.cloud_bridge.data_cast import CustomJSONEncoder
from engine_core.engine_impl.engine_client_adapter import DriverAdapter
from engine_core.engine_impl.drivers.driver_observatble import driver_subject_manager, DriverListener
from engine_core.engine_impl.drivers.driver_observatble.robot_controller_driver_listener import RobotDriverListener
from engine_core.engine_impl.drivers.driver_observatble.user_controller_driver_listener import UserDriverListener
from engine_core.engine_route.cloud_rpa_run_context import cloud_rpa_context
from engine_core.utils import HmacUtil

DEF_TOPIC_SERVER = "GID_CHAT_RPA_TASK_CMD@@@"

DEF_TOPIC_CLIENT = "RPA_"


class MqttClientDriver(DriverAdapter):
    DRIVER_CLIENT_TOPIC = 'TP_CHAT_RPA_DEVICE'
    TASK_CLIENT_TOPIC = 'TP_CHAT_RPA_TASK_CMD'

    def __init__(self, client: Client, sign_key_name, client_id, target_id, trace_id, script_path,
                 is_load_script_path=False, verify_sign=True, role='robot'):
        super().__init__()
        self.logger = cloud_rpa_context.logger_comm
        self.counter = 0
        self.device_topic = self.DRIVER_CLIENT_TOPIC
        self.client_id = client_id
        self.mqtt_client = client
        self.mqtt_client.on_log = self.on_log
        self.mqtt_client.on_connect = self.on_connect
        self.mqtt_client.on_message = self.on_message
        self.mqtt_client.on_disconnect = self.on_disconnect
        self.futures = {}
        self.trace_id = trace_id
        self.targetId = target_id
        self.task_topic = self.TASK_CLIENT_TOPIC + '/p2p/' + DEF_TOPIC_SERVER + target_id
        self.server_topic = self.TASK_CLIENT_TOPIC + '/p2p/' + DEF_TOPIC_SERVER + client_id
        self.device_p2p_topic = self.device_topic + "/p2p/" + DEF_TOPIC_SERVER + target_id
        self.task_p2p_topic = self.TASK_CLIENT_TOPIC + "/p2p/" + DEF_TOPIC_SERVER + target_id
        self.script_path = script_path
        self.init = True
        self.is_load_script_path = is_load_script_path
        self.hmac_util = HmacUtil(shared_key=sign_key_name)
        self.verify_sign = verify_sign
        self.received_chunks = {}
        self.role = role
        if role == 'robot':
            self.message_pipes: DriverListener = RobotDriverListener(self, target_id, self.targetId, role)
            if cloud_rpa_context.current_user_driver_adapter is None:
                cloud_rpa_context.current_user_driver_adapter = self
            cloud_rpa_context.current_robot_driver_adapter = self
        else:
            cloud_rpa_context.current_user_driver_adapter = self
            self.message_pipes: DriverListener = UserDriverListener(self, target_id, self.targetId, role)
        driver_subject_manager.attach(self.message_pipes)
        self.logger.info("[initMqtt],MqttConfig初始化完成,brokerUrl={},client_id={}", 'brokerUrl', client_id)

    @staticmethod
    def create_new_client(client_id, instance_id, access_key, secret_key):
        mqtt_client = mqtt.Client(client_id, protocol=mqtt.MQTTv311, clean_session=True)
        _instance_id = instance_id
        user_name = 'Signature' + '|' + access_key + '|' + _instance_id
        password = base64.b64encode(
            hmac.new(secret_key.encode(), client_id.encode(), sha1).digest()).decode()
        mqtt_client.username_pw_set(user_name, password)
        brokerUrl = _instance_id + '.mqtt.aliyuncs.com'
        mqtt_client.connect(brokerUrl, 1883, 60)
        return mqtt_client

    @staticmethod
    def create_new_client_with_auth_token(client_id, instance_id, access_key, access_token):
        mqtt_client = mqtt.Client(client_id, protocol=mqtt.MQTTv311, clean_session=True)
        _instance_id = instance_id
        userName = f"Token|{access_key}|{instance_id}"
        password = f"RW|{access_token}"
        mqtt_client.username_pw_set(userName, password)
        brokerUrl = _instance_id + '.mqtt.aliyuncs.com'
        mqtt_client.connect(brokerUrl, 1883, 60)
        return mqtt_client

    def run_forever(self):
        self.mqtt_client.loop_forever()

    def on_message(self, client, userdata, msg):
        self.logger.info('[on_message],topic={},messageId={},msg={} ', msg.topic, str(msg.mid), str(msg.payload))
        """
        处理接收到的消息。
        如果是分块消息，则进行重组；否则直接处理单个消息。
        """
        topic_parts = msg.topic.split('/')
        payload = None
        if len(topic_parts) >= 6 and topic_parts[3] == 'chunk':
            # 分块消息的主题格式：client_id/chunk/trace_id/index/total_chunks
            _, _, _, _, trace_id, index, total_chunks = topic_parts
            index = int(index)
            total_chunks = int(total_chunks)

            # 将分块存储到缓存中
            self.received_chunks.setdefault(trace_id, {})[index] = msg.payload.decode('utf-8')

            # 检查是否收到所有分块
            if len(self.received_chunks[trace_id]) == total_chunks:
                return self.__reassemble_message(trace_id, total_chunks)
            return None
        else:
            # 单个消息的处理逻辑
            from_topic = topic_parts[0]
            to_topic = topic_parts[-1]
            if self.DRIVER_CLIENT_TOPIC == from_topic or self.TASK_CLIENT_TOPIC == from_topic:
                payload = json.loads(msg.payload)
                try:
                    if "sign" in payload:
                        sign = payload['sign']
                        if self.verify_sign:
                            result = self.hmac_util.verify_message({
                                "data": payload['data'],
                                "action": payload['action'],
                            }, sign)
                            self.logger.info("verify_message,result={}", str(result))
                    if payload.__contains__('fromTopic'):
                        from_topic = payload['fromTopic'].split('@@@')[-1]
                        driver_subject_manager.notify_message_to_topic(str(from_topic), str(to_topic), payload)
                    else:
                        driver_subject_manager.notify_message_to_user("user", from_topic, to_topic, payload)
                except Exception as e:
                    self.logger.exception('[on_message],topic={},msg={},{}', msg.topic, str(msg.payload), e)
                    return False
                except BaseException as e:
                    self.logger.exception('[on_message],topic={},msg={},{}', msg.topic, str(msg.payload), e)
                    return None
            else:
                # normal 消息体 用于转发
                driver_subject_manager.notify_message_to_user("user", from_topic, to_topic, payload)
                return None

    def clear_done_action_id(self, action_id, result):
        future = self.futures.pop(action_id, None)
        if future is None:
            return True
        if result is None:
            future.set_exception(RuntimeError(result))
        future.set_result(result)

    def __reassemble_message(self, trace_id, total_chunks):
        """
        重组分块消息。
        """
        try:
            # 按索引顺序重组消息
            chunks = [self.received_chunks[trace_id][i] for i in range(total_chunks)]
            final_message = ''.join(chunks)

            # 处理重组后的完整消息
            self.__handle_single_message(final_message)

            # 清理缓存
            del self.received_chunks[trace_id]
        except Exception as e:
            print(f"Failed to reassemble message for trace_id {trace_id}: {e}")

    def __handle_single_message(self, message):
        """
        处理单个消息（包括重组后的完整消息）。
        """
        try:
            payload = json.loads(message)
            if "sign" in payload:
                sign = payload['sign']
                if self.verify_sign:
                    result = self.hmac_util.verify_message({
                        "data": payload['data'],
                        "action": payload['action'],
                    }, sign)
                    self.logger.info("verify_message,result={}", str(result))
            # driver_subject_manager.notify_message_to_topic()
            action = payload.get('action', None)
            action_id = payload.get('actionId', None)
            result = payload.get('data', None)
            if action == 'envReady':
                self.message_pipes.driver_ready(self, payload)
                if self.script_path:
                    self.run_script_by_mqtt()
                self.logger.info('远程设备准备完成，deviceId={}', self.client_id)
            elif action == 'uploadActionData':
                self.logger.info('[uploadActionData],payload={}', str(payload))
                future = self.futures.pop(action_id, None)
                if future is None:
                    return True
                if result is None:
                    future.set_exception(RuntimeError(result))
                future.set_result(result)
            elif action == 'switchDevices':
                self.logger.info('[switchDevices],payload={}', str(payload))
                future = self.futures.pop(action_id, None)
                if future is None:
                    return True
                if result is None:
                    future.set_exception(RuntimeError(result))
                future.set_result(result)
            elif action == 'eventAction':
                self.logger.info('[eventHandler],payload={}', payload)
                data = payload.get('data', None)
                method_name = data.get('methodName', None)
                from engine_core.client_devices_manager import event_handler
                func = event_handler.get(method_name)
                if func:
                    func(data['params'])
            elif action == 'deactivateEngine':
                self.logger.info('[deactivateEngine],clientId={}', self.client_id)
                cloud_rpa_context.get_payload().exit = True
                sys.exit(0)
            elif action == 'checkHealth':
                self.push_health_msg()
            elif action == 'activateEngine':
                self.logger.info('[activateEngine],引擎激活启动,payload={}', payload)
            else:
                self.logger.info('[on_message],payload={}', payload)
            return True
        except Exception as e:
            self.logger.exception('[on_message],topic={},msg={},{}', message.topic, str(message.payload), e)
            return False

    def p2p_push_message(self, topic, data):
        self.logger.info('[p2p_push_message_start],topic={},data={}', topic, str(data))
        if self.verify_sign:
            sign = self.hmac_util.sign_message({
                "data": data['data'],
                "action": data['action'],
            })
            data['sign'] = sign
        message_info = self.mqtt_client.publish(topic, json.dumps(data, cls=CustomJSONEncoder, ensure_ascii=False),
                                                qos=2)
        # message_info.wait_for_publish(timeout=30)
        self.logger.info('[p2p_push_message_end],topic={},data={},message={}', topic, str(data), message_info)
        return message_info

    def on_connect(self, client, userdata='', flags=0, rc=0):
        if self.init:
            self.logger.info('[on_connect],Connected with result code userdata={},flags={},rc={}', str(userdata), flags,
                             rc)
            self.push_config()
            self.init = False

    def on_disconnect(self, client, userdata, rc):
        if rc != 0:
            self.logger.warning('[on_disconnect],pid={},clientId={},rc={} ', os.getpid(), self.client_id, rc)

    def run_script_by_mqtt(self):
        pass
