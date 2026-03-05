# -*- coding:utf-8 -*-
# Time:2024/7/29 16:55
# Author:秋田
# FileName:app.py
# SoftWare:PyCharm
import atexit
import random
import string
import time
import uuid

from autoAi import TextUtils
from engine_bridge.cloud_bridge.engine_context import EngineContext
from engine_core.client_devices_manager import client_device_manager
from engine_core.engine_impl.drivers.mqtt_clients import MQTTClientSingleton
from engine_core.engine_impl.drivers.mqtt_driver import MqttClientDriver
from engine_core.engine_route.cloud_rpa_run_context import cloud_rpa_context

DEF_TOPIC_SERVER = "GID_CHAT_RPA_TASK_CMD@@@"

DEF_TOPIC_CLIENT = "RPA_"


def progress_exit_handler():
    print("程序正在退出...")
    if cloud_rpa_context.current_robot_driver_adapter is not None:
        print("程序正在退出结束命令")
        cloud_rpa_context.current_robot_driver_adapter.push_exit_msg()
    cloud_rpa_context.logger_comm.info("日志关闭")
    cloud_rpa_context.logger.info("日志关闭")
    cloud_rpa_context.logger.remove(None)
    cloud_rpa_context.logger_comm.remove(None)


def ready_callback(payload):
    if payload.get("data", None) is None or payload['data'].get('payload', None) is None:
        cloud_rpa_context.logger.warning("payload  is None")
    else:
        cloud_rpa_context.append_system_locals("payload", payload['data']['payload'])
    device_id = payload.get("data", {}).get("deviceId")
    engine_support_types = payload.get("data", {}).get("engineSupportTypes")
    engine_connect_way = payload.get("data", {}).get("engineConnectWay")
    engine_device = payload.get("data", {}).get('engineRunDevice', 'LOCAL')
    if isinstance(engine_support_types, str):
        engine_context = EngineContext(device_id, engine_support_types, engine_connect_way=engine_connect_way)
        engine_context.engine_remote_devices = engine_device
        cloud_rpa_context.append_system_locals('engine_client',
                                        {f"{device_id}": {f"{device_id}_{engine_support_types}": engine_context}})
        cloud_rpa_context.append_system_locals('engine_current_client', f"{device_id}_{engine_support_types}")
    elif isinstance(engine_support_types, list):
        engine_contexts = {}
        engine = ''
        for engine in engine_support_types:
            engine_context = EngineContext(device_id, engine, engine_connect_way=engine_connect_way)
            engine_contexts.update({f"{device_id}_{engine}": engine_context})
        cloud_rpa_context.append_system_locals('engine_client', {f"{device_id}": engine_contexts})
        cloud_rpa_context.append_system_locals('engine_current_client', f"{device_id}_{engine}")
    else:
        raise ValueError("un support value about engine")
    cloud_rpa_context.is_running = True


def ready_for_user_impl(payload):
    # 用户交互页面
    if payload.get("data", None) is None or payload['data'].get('payload', None) is None:
        cloud_rpa_context.logger.warning("payload  is None")
    else:
        cloud_rpa_context.append_system_locals("payload", payload['data']['payload'])
    device_id = payload.get("data", {}).get("deviceId")
    engine_support_types = payload.get("data", {}).get("engineSupportTypes")
    engine_connect_way = payload.get("data", {}).get("engineConnectWay")
    engine_device = payload.get("data", {}).get('engineRunDevice', 'LOCAL')
    if isinstance(engine_support_types, str):
        engine_context = EngineContext(device_id, engine_support_types, engine_connect_way=engine_connect_way)
        engine_context.engine_remote_devices = engine_device
        cloud_rpa_context.append_system_locals('engine_client',
                                        {f"{device_id}": {f"{device_id}_{engine_support_types}": engine_context}})
        cloud_rpa_context.append_system_locals('engine_current_client', f"{device_id}_{engine_support_types}")
    elif isinstance(engine_support_types, list):
        engine_contexts = {}
        engine = ''
        for engine in engine_support_types:
            engine_context = EngineContext(device_id, engine, engine_connect_way=engine_connect_way)
            engine_contexts.update({f"{device_id}_{engine}": engine_context})
        cloud_rpa_context.append_system_locals('engine_client', {f"{device_id}": engine_contexts})
        cloud_rpa_context.append_system_locals('engine_current_client', f"{device_id}_{engine}")
    else:
        raise ValueError("un support value about engine")


def async_main_with_mqtt_impl(targetId, client_id=None, logger_switch=True, ak='', sk='', instance_id='', rpc_signed='',
                              role='robot'):
    if cloud_rpa_context.is_running:
        return
    if TextUtils.isEmpty(client_id):
        device_id = ''.join(random.sample(string.digits + string.ascii_letters, 10))
        client_id = f"{DEF_TOPIC_CLIENT}{device_id}"
    logger_app = cloud_rpa_context.logger
    atexit.register(progress_exit_handler)
    cloud_rpa_context.current_devices_id = targetId
    cloud_rpa_context.devices_list.update({targetId: ""})
    cloud_rpa_context.append_system_locals("clientId", DEF_TOPIC_SERVER + targetId)
    driver_targetId = targetId
    traceId = str(uuid.uuid4()).replace("-", "")
    is_rpc_signed = False
    if rpc_signed == '' or rpc_signed is None:
        is_rpc_signed = True
    client = MQTTClientSingleton()
    if client.client is None:
        client.initialize(client_id=f"{DEF_TOPIC_SERVER}{client_id}",
                          instance_id=instance_id,
                          access_key=ak,
                          secret_key=sk)
    mqtt_client = client.client
    mqtt_driver = MqttClientDriver(client=mqtt_client, sign_key_name=rpc_signed, client_id=client_id,
                                   target_id=driver_targetId,
                                   trace_id=traceId,
                                   script_path=None, is_load_script_path=True, verify_sign=is_rpc_signed,
                                   role=role)
    client_device_manager.register_client(targetId, mqtt_driver)
    client_device_manager.add_user_client(targetId, mqtt_driver)
    try:
        if not mqtt_client.is_connected():
            mqtt_client.loop_start()
            logger_app.info("mqtt_client.loop_start")
        else:
            mqtt_driver.on_connect(mqtt_client)
    except Exception as e:
        logger_app.exception("[mqtt_client.loop_start_exception]", e)
    max_retry = 600
    while not cloud_rpa_context.is_running and max_retry > 0:
        time.sleep(1)
        max_retry -= 1
    logger_app.info("mqtt_client.is_running")
    if not cloud_rpa_context.is_running:
        logger_app.error("MQTT 初始化失败,请检查网络是否正常")
        raise RuntimeError("请检查网络是否正常，长时间未能链接到机器人")
    if not logger_switch:
        logger_app.info("日志关闭")
        logger_app.remove(None)


def async_main_with_mqtt_token_impl(targetId,
                                    clientId=''.join(random.sample(string.digits + string.ascii_letters, 10)),
                                    logger_switch=True,
                                    ak='',
                                    token='',
                                    instance_id='',
                                    rpc_signed='',
                                    role='robot'):
    if cloud_rpa_context.is_running:
        return
    logger_app = cloud_rpa_context.logger
    atexit.register(progress_exit_handler)
    cloud_rpa_context.current_devices_id = targetId
    cloud_rpa_context.devices_list.update({targetId: ""})
    cloud_rpa_context.append_system_locals("clientId", DEF_TOPIC_SERVER + targetId)
    driver_targetId = targetId
    client_id = f"{DEF_TOPIC_SERVER}{clientId}"
    traceId = str(uuid.uuid4()).replace("-", "")
    is_rpc_signed = False
    if rpc_signed == '' or rpc_signed is None:
        is_rpc_signed = True
    client = MQTTClientSingleton()
    if client.client is None:
        client.initialize(client_id=client_id,
                          instance_id=instance_id,
                          access_key=ak,
                          access_token=token)
    mqtt_client = client.client
    mqtt_driver = MqttClientDriver(client=mqtt_client, sign_key_name=rpc_signed, client_id=clientId,
                                   target_id=driver_targetId,
                                   trace_id=traceId,
                                   script_path=None, is_load_script_path=True, verify_sign=is_rpc_signed,
                                   role=role)

    client_device_manager.register_client(targetId, mqtt_driver)
    if role == 'user':
        client_device_manager.add_user_client(targetId, mqtt_driver)
    try:
        if not mqtt_client.is_connected():
            mqtt_client.loop_start()
            logger_app.info("mqtt_client.loop_start")
        else:
            mqtt_driver.on_connect(mqtt_client)
    except Exception as e:
        logger_app.exception("[mqtt_client.loop_start_exception]", e)
    max_retry = 600
    while not cloud_rpa_context.is_running and max_retry > 0:
        time.sleep(1)
        max_retry -= 1
    logger_app.info("mqtt_client.is_running")
    if not cloud_rpa_context.is_running:
        logger_app.error("MQTT 初始化失败,请检查网络是否正常")
        raise RuntimeError("请检查网络是否正常，长时间未能链接到机器人")
    if not logger_switch:
        logger_app.info("日志关闭")
        logger_app.remove(None)


def async_main_with_websocket_impl(targetId, ws_url, client_id=None, logger_switch=True, role='robot'):
    """
    WebSocket 方式连接引擎的实现入口。

    参数:
        targetId: 目标设备 ID
        ws_url:   WebSocket 客户端连接地址（当前实现中未直接使用，预留给未来的 WebSocket 驱动）
        client_id: 客户端 ID（可选）
        logger_switch: 是否保留日志
        role: 角色（robot / user）

    目前 EngineCore 侧尚未提供独立的 WebSocket 驱动，这里暂时复用 MQTT 实现，
    仅在接口层面与 WebSocket 入口函数保持一致，后续可在此处替换为真正的 WebSocket driver。
    """
    return async_main_with_mqtt_impl(
        targetId=targetId,
        client_id=client_id,
        logger_switch=logger_switch,
        ak='',
        sk='',
        instance_id='',
        rpc_signed='',
        role=role,
    )


def async_main_with_websocket_token_impl(targetId,
                                         ws_url,
                                         clientId=''.join(
                                             random.sample(string.digits + string.ascii_letters, 10)),
                                         logger_switch=True,
                                         token='',
                                         role='robot'):
    """
    WebSocket + token 方式连接引擎的实现入口。

    参数:
        targetId: 目标设备 ID
        ws_url:   WebSocket 客户端连接地址（当前实现中未直接使用，预留给未来的 WebSocket 驱动）
        clientId: 客户端 ID
        logger_switch: 是否保留日志
        token: 访问令牌
        role: 角色（robot / user）

    当前同样复用 MQTT token 实现，后续可在此处替换为 WebSocket 驱动逻辑。
    """
    return async_main_with_mqtt_token_impl(
        targetId=targetId,
        clientId=clientId,
        logger_switch=logger_switch,
        ak='',
        token=token,
        instance_id='',
        rpc_signed='',
        role=role,
    )

def set_user_agent_message_callback_impl(user_agent_callback):
    client_device_manager.set_user_agent_callback(user_agent_callback)
