# -*- coding:utf-8 -*-
# Time:3/28/25 AM10:13
# Author:秋田
# FileName:mqtt_clients.py
# SoftWare:PyCharm
import base64
import hmac
import threading
from hashlib import sha1

from paho.mqtt import client as mqtt


class MQTTClientSingleton:
    _instance = None
    _lock = threading.Lock()
    _client = None

    def __new__(cls):
        if not cls._instance:
            with cls._lock:
                if not cls._instance:
                    cls._instance = super().__new__(cls)
        return cls._instance

    def initialize(self, client_id, instance_id, access_key, secret_key=None, access_token=None):
        if self._client is not None:
            return self._client
        if secret_key:
            self._client = mqtt.Client(client_id, protocol=mqtt.MQTTv311, clean_session=True)
            user_name = f"Signature|{access_key}|{instance_id}"
            password = base64.b64encode(
                hmac.new(secret_key.encode(), client_id.encode(), sha1).digest()
            ).decode()
        elif access_token:
            self._client = mqtt.Client(client_id, protocol=mqtt.MQTTv311, clean_session=True)
            user_name = f"Token|{access_key}|{instance_id}"
            password = f"RW|{access_token}"
        else:
            raise ValueError("必须提供 secret_key 或 access_token")
        self._client.username_pw_set(user_name, password)
        broker_url = f"{instance_id}.mqtt.aliyuncs.com"
        self._client.connect(broker_url, 1883, 60)
        return self._client

    @property
    def client(self):
        return self._client


if __name__ == '__main__':
    print(MQTTClientSingleton().client)
