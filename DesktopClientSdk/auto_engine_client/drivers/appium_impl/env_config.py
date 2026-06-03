# -*- coding:utf-8 -*-
from auto_engine_client.drivers._dispatch import _r, _g

_mod = _r(0x02)
load_android_sdk_env_from_project_config = _g(_mod, 'load_android_sdk' + '_env_from_project_config')