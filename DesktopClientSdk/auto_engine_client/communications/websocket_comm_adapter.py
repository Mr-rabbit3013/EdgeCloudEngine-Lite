# -*- coding:utf-8 -*-
# Time:1/20/25 AM11:25
# Author:秋田
# FileName:websocket_comm_adapter.py
# SoftWare:PyCharm
# WebSocket 服务端通信适配器：作为服务端接受客户端连接，与 BaseCommAdapter 接口对齐

import atexit
import asyncio
import json
import logging
import threading
from types import SimpleNamespace
from urllib.parse import urlparse

# 进程退出标记（用于在收到消息时提前跳过，避免在解释器关闭阶段继续创建任务）
_shutdown_event = threading.Event()

try:
    # 全局回调事件循环：所有上层回调都应在该 loop 中执行，避免 loop 不一致
    _callback_loop: asyncio.AbstractEventLoop | None = None
except BaseException as e:
    print(e)


def set_callback_loop(loop: asyncio.AbstractEventLoop) -> None:
    """
    由外部显式设置统一使用的回调事件循环。
    如果不设置，则在第一次初始化时尝试捕获当前线程的事件循环。
    """
    global _callback_loop
    _callback_loop = loop


def _on_process_exit():
    _shutdown_event.set()
    try:
        inst = WebSocketCommunicationAdapter.get_instance()
        if getattr(inst, "stop_server_loop", None):
            inst.stop_server_loop()
    except Exception:
        pass


atexit.register(_on_process_exit)

from auto_engine_client.cloud_engine_context import logger
from auto_engine_client.communications.base_comm_adapter import BaseCommAdapter, CommunicationConfig
from auto_engine_client.communications.observables.comm_observatble import ExtendedObservable, CommunicationListener
from auto_engine_client.models import BaseProtoModel
from auto_engine_client.utils.rpc_sign_utils import sign

try:
    import websockets
    from websockets.server import serve

    HAS_WEBSOCKETS = True
except ImportError:
    HAS_WEBSOCKETS = False

try:
    from engine_bridge.cloud_bridge.data_cast import CustomJSONEncoder
except ImportError:
    CustomJSONEncoder = None


# 与 MQTT 的 message 对象兼容：提供 .payload 和 .topic
class _WsMessage:
    def __init__(self, topic: str, payload):
        self.topic = topic
        self.payload = payload


class WebSocketCommunicationAdapter(BaseCommAdapter):
    """WebSocket 服务端适配器：本进程作为 WS 服务端，客户端连上来后按 topic/client_id 收发消息。"""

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
            logger.debug("WebSocketCommunicationAdapter 初始化完成")
            # 若外部尚未设置回调 loop，则尝试捕获当前线程的事件循环作为统一回调循环
            global _callback_loop
            if _callback_loop is None:
                try:
                    _callback_loop = asyncio.get_event_loop()
                except RuntimeError:
                    _callback_loop = None
        self.TAG = "WebSocketCommunicationAdapter"
        self.config = None
        self._comm_config: CommunicationConfig = None
        # 有注册 topic/client_id 的客户端：client_id -> websocket
        self._clients = {}
        # 按远端地址记录的客户端："{ip}:{port}" -> websocket
        self._remote_clients = {}
        self._clients_lock = threading.Lock()
        self._topics = []
        self._server = None
        self._loop = None
        self._server_thread = None
        self._ws_callback_observable = ExtendedObservable()

    @classmethod
    def create_server(cls, config: CommunicationConfig):
        """
        启动 WebSocket 服务端（在后台线程中运行）。调用方必须在启动后保活主线程，
        例如在 init_cloud_engine() 之后调用 engine_core.wait_until_shutdown()，
        否则主线程退出会导致主进程“失活”、线程池报错。
        """
        if cls._instance is None:
            cls._instance = WebSocketCommunicationAdapter()
        if cls._instance._server_thread is None or not cls._instance._server_thread.is_alive():
            cls._instance.init(config)
        return cls._instance

    def _parse_server_uri(self, server_uri: str):
        """从 server_uri 解析 (host, port)。支持 'ws://host:port' 或 'host:port'。"""
        if not server_uri:
            return "0.0.0.0", 8765
        s = (server_uri or "").strip()
        if s.startswith("ws://"):
            parsed = urlparse(s)
            host = parsed.hostname or "0.0.0.0"
            port = parsed.port or 8765
            return host, port
        if s.startswith("wss://"):
            parsed = urlparse(s)
            host = parsed.hostname or "0.0.0.0"
            port = parsed.port or 443
            return host, port
        if ":" in s:
            host, _, port_str = s.rpartition(":")
            try:
                return host or "0.0.0.0", int(port_str)
            except ValueError:
                pass
        return "0.0.0.0", 8765

    def init(self, comm_config: CommunicationConfig):
        if not HAS_WEBSOCKETS:
            logger.error("%s 需要安装 websockets: pip install websockets", self.TAG)
            self._ws_callback_observable.connect_failed(Exception("websockets not installed"))
            return
        logger.info("%s init WebSocket server", self.TAG)
        self._comm_config = comm_config
        self.config = getattr(comm_config, "engine_config", None) or SimpleNamespace()
        server_uri = getattr(self.config, "server_uri", None) or "0.0.0.0:8765"
        host, port = self._parse_server_uri(server_uri)
        self._server_thread = threading.Thread(
            target=self._run_server,
            args=(host, port),
            daemon=False,
        )
        self._server_thread.start()

    def stop_server_loop(self):
        """由信号处理或 atexit 调用，停止事件循环以使服务线程退出，从而让主进程能正常退出。"""
        try:
            if self._loop is not None and not self._loop.is_closed():
                self._loop.call_soon_threadsafe(self._loop.stop)
        except Exception as e:
            logger.debug("%s stop_server_loop: %s", self.TAG, e)

    def _run_server(self, host: str, port: int):
        """
        在当前线程中运行 WebSocket server。

        优化点：
        - 优先复用当前线程已有的事件循环，避免无意义 new_loop
        - 使用 run_forever 进行阻塞等待，生命周期由外部 stop 控制
        """
        try:
            # 尝试复用当前线程的事件循环；没有则创建一个新的
            try:
                loop = asyncio.get_event_loop()
            except RuntimeError:
                loop = asyncio.new_event_loop()
                asyncio.set_event_loop(loop)
            self._loop = loop

            # 启动 WebSocket 服务协程
            self._loop.create_task(self._serve(host, port))

            # 使用事件循环自身的循环机制阻塞等待
            self._loop.run_forever()
        except Exception as e:
            logger.exception("%s server error: %s", self.TAG, e)
            self._ws_callback_observable.connect_failed(e)
        finally:
            # 退出时尽量清理未完成任务并关闭事件循环
            try:
                if self._loop and not self._loop.is_closed():
                    pending = asyncio.all_tasks(loop=self._loop)
                    for task in pending:
                        task.cancel()
                    if pending:
                        self._loop.run_until_complete(
                            asyncio.gather(*pending, return_exceptions=True)
                        )
                    self._loop.close()
            except Exception:
                pass

    async def _serve(self, host: str, port: int):
        """
        创建并运行 WebSocket server，直到事件循环停止或 server 被显式关闭。

        注意：
        - 避免使用永不完成的 Future 来阻塞，以便在退出时能优雅处理 CancelledError。
        """
        server_uri = f"ws://{host}:{port}"
        # 先显式创建 server 对象，方便配合 wait_closed 做优雅退出
        self._server = await serve(
            self._handler,
            host,
            port,
            ping_interval=20,
            ping_timeout=20,
            close_timeout=5,
        )
        logger.info("%s WebSocket server listening on %s", self.TAG, server_uri)
        try:
            # 等待 server 关闭；事件循环停止或外部调用 server.close() 时会触发 CancelledError
            await self._server.wait_closed()
        except asyncio.CancelledError:
            # 退出阶段被取消是预期行为，避免抛出异常导致 "coroutine ignored GeneratorExit"
            logger.debug("%s _serve cancelled during shutdown", self.TAG)
            raise

    async def _handler(self, websocket):
        client_id = None
        remote = f"{websocket.remote_address[0]}:{websocket.remote_address[1]}"
        try:
            # 先按 remote 地址记录 websocket，便于后续广播，并回调上层通知有客户端连接
            with self._clients_lock:
                is_reconnect = remote in self._remote_clients
                self._remote_clients[remote] = websocket
            logger.debug("%s client connected from %s (reconnect=%s)", self.TAG, remote, is_reconnect)
            try:
                self._ws_callback_observable.connect_complete(
                    reconnect=is_reconnect,
                    server_uri=f"client://{remote}",
                )
            except Exception as e:
                logger.exception(
                    "%s connect_complete callback error for remote=%s: %s",
                    self.TAG,
                    remote,
                    e,
                )

            async for raw in websocket:
                try:
                    if isinstance(raw, bytes):
                        text = raw.decode("utf-8", errors="replace")
                    else:
                        text = raw
                    data = json.loads(text)
                except (json.JSONDecodeError, TypeError):
                    logger.warning("%s invalid json from %s: %s", self.TAG, remote, raw[:200])
                    continue
                if not isinstance(data, dict):
                    continue
                msg_type = data.get("type") or data.get("action")
                if msg_type == "register" or "client_id" in data and not client_id:
                    new_client_id = data.get("client_id", "").strip()
                    if new_client_id:
                        client_id = new_client_id
                        # 判断是否为重连：该 client_id 是否已在字典中存在
                        with self._clients_lock:
                            is_reconnect = client_id in self._clients
                            self._clients[client_id] = websocket
                        logger.info(
                            "%s client registered: %s (reconnect=%s)",
                            self.TAG,
                            client_id,
                            is_reconnect,
                        )
                # 解析 topic：优先使用显式 topic，其次在初始化命令(initConfig)中解析 clientTopic/serverTopic
                topic = data.get("topic")
                action = data.get("action")
                if action == "initConfig":
                    # 为后续发送场景建立 topic -> websocket 的映射（如通过 push_topic 精确投递）
                    if topic:
                        with self._clients_lock:
                            self._clients.setdefault(topic, websocket)
                    else:
                        topic = client_id or ""
                msg = _WsMessage(topic=topic, payload=text)
                # 始终在当前线程同步调用回调，保证一定能进入下游（不依赖其他 loop 是否在运行）
                self._dispatch_message_sync(topic, msg)
        except websockets.exceptions.ConnectionClosed as e:
            logger.debug("%s connection closed: %s", self.TAG, e)
        except Exception as e:
            logger.exception("%s handler error: %s", self.TAG, e)
        finally:
            with self._clients_lock:
                if client_id and self._clients.get(client_id) == websocket:
                    del self._clients[client_id]
                if self._remote_clients.get(remote) == websocket:
                    del self._remote_clients[remote]
            if client_id:
                logger.debug("%s client disconnected: %s", self.TAG, client_id)
            else:
                logger.debug("%s client disconnected: %s", self.TAG, remote)

    def _dispatch_message_sync(self, topic: str, msg: _WsMessage):
        """
        同步回调分发：在当前线程直接调用 Observable，保证每次收到消息都会进入下游。
        """
        if _shutdown_event.is_set():
            return
        try:
            self._ws_callback_observable.message_arrived(topic, msg)
        except RuntimeError as e:
            if "cannot schedule new futures" in str(e) or "interpreter shutdown" in str(e):
                logger.debug("%s 忽略消息（进程已关闭）: %s", self.TAG, e)
            else:
                raise

    async def _dispatch_message(self, topic: str, msg: _WsMessage):
        """
        协程形式的回调分发函数。

        这样可以安全地通过 run_coroutine_threadsafe 投递到指定事件循环中，
        同时内部仍然以同步方式调用上层的 Observable。
        """
        if _shutdown_event.is_set():
            return
        try:
            self._ws_callback_observable.message_arrived(topic, msg)
        except RuntimeError as e:
            # 解释器关闭 / 线程池已关闭 时抛出的异常，安全忽略
            if "cannot schedule new futures" in str(e) or "interpreter shutdown" in str(e):
                logger.debug("%s 忽略消息（进程已关闭）: %s", self.TAG, e)
            else:
                raise

    def register_listener(self, listener: CommunicationListener):
        self._ws_callback_observable.add_observer(listener)

    def unregister_listener(self, listener: CommunicationListener):
        self._ws_callback_observable.remove_observer(listener)

    def connect_complete(self, reconnect, serverURI):
        pass

    def connection_lost(self):
        pass

    def message_arrived(self, topic, message):
        pass

    def delivery_complete(self, token):
        pass

    def connect_failed(self, failedReason):
        pass

    def send_file_to_service(self, file_name, bytes_data):
        if bytes_data is None:
            return ""
        # TODO: 按需实现文件上传（如通过 OSS 或 WS 二进制帧）
        pass

    def rev_file_from_servers(self, file_name):
        if not file_name:
            return None
        # TODO: 按需实现
        pass

    def publish_message(self, from_client, to_client, proto_model):
        if proto_model is None:
            return
        self._run_publish_message(from_client, to_client, proto_model)

    def _run_publish_message(self, from_client, to_client, proto_model):
        if not isinstance(proto_model, BaseProtoModel):
            return
        encoder = CustomJSONEncoder if CustomJSONEncoder else json.JSONEncoder
        message = json.dumps(proto_model, cls=encoder)
        try:
            rpc_key = getattr(self.config, "rpc_share_key", None) or ""
            if rpc_key:
                signed = sign(key=rpc_key, message_bytes=message.encode("utf-8"))
            else:
                signed = message.encode("utf-8")
            payload = signed.decode("utf-8") if isinstance(signed, bytes) else signed
        except Exception as e:
            logger.warning("%s sign failed, send raw: %s", self.TAG, e)
            payload = message
        self._send_to_client(to_client, payload)

    def _send_ws(self, ws, payload: str):
        try:
            # 若当前已在事件循环线程内，run_coroutine_threadsafe 会死锁，改用 create_task 异步发送
            try:
                running_loop = asyncio.get_running_loop()
            except RuntimeError:
                running_loop = None
            if running_loop is self._loop:
                try:
                    asyncio.ensure_future(ws.send(payload), loop=self._loop)
                except RuntimeError as e:
                    if "cannot schedule new futures" in str(e) or "interpreter shutdown" in str(e):
                        return
                    raise
            else:
                try:
                    future = asyncio.run_coroutine_threadsafe(
                        ws.send(payload),
                        self._loop,
                    )
                    future.result(timeout=10)
                except RuntimeError as e:
                    if "cannot schedule new futures" in str(e) or "interpreter shutdown" in str(e):
                        return
                    raise
        except Exception as e:
            logger.exception("%s send failed: %s", self.TAG, e)

    def _send_to_client(self, client_id: str, payload: str):
        with self._clients_lock:
            ws = self._clients.get(client_id)
            registered_ids = list(self._clients.keys())
            # 当前所有连接的 websocket（按 remote 地址记录）
            all_ws = list(self._remote_clients.values())
        if ws is None:
            # 找不到指定 client_id，改为对所有连接进行广播
            logger.warning(
                "%s no client for id: %s, registered clients: %s, broadcast to %d connections",
                self.TAG,
                client_id,
                registered_ids,
                len(all_ws),
            )
            for target_ws in set(all_ws):
                self._send_ws(target_ws, payload)
            return
        # 正常按 client_id 单播
        self._send_ws(ws, payload)

    def remove_subscribe_to_topic(self, topic):
        if not topic:
            return
        try:
            if topic in self._topics:
                self._topics.remove(topic)
        except Exception as ex:
            logger.debug("%s remove_subscribe_to_topic %s", self.TAG, ex)

    def add_subscribe_to_topic(self, topic):
        if not topic:
            return
        if topic not in self._topics:
            self._topics.append(topic)

    def is_connected(self):
        with self._clients_lock:
            return len(self._clients) > 0 or len(self._remote_clients) > 0


def create_websocket_adapter(name, comm_config: CommunicationConfig):
    """创建并启动 WebSocket 服务端适配器（可在单独线程中调用）。"""
    WebSocketCommunicationAdapter.create_server(comm_config)
