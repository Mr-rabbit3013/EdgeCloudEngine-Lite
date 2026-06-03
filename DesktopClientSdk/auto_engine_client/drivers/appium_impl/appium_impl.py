# -*- coding:utf-8 -*-
from auto_engine_client.drivers._dispatch import _r, _g

_mod = _r(0x02)
EngineAppiumClient = _g(_mod, 'EngineApp' + 'iumClient')
load_android_sdk_env_from_project_config = _g(_mod, 'load_android_sdk' + '_env_from_project_config')
get_android_device_list = _g(_mod, 'get_android_d' + 'evice_list')
get_android_device_config = _g(_mod, 'get_android_dev' + 'ice_config')