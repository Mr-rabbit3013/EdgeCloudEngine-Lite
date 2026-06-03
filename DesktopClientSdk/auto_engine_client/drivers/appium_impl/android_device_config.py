# -*- coding:utf-8 -*-
from auto_engine_client.drivers._dispatch import _r, _g

_mod = _r(0x02)
get_android_device_list = _g(_mod, 'get_android_d' + 'evice_list')
get_android_device_config = _g(_mod, 'get_android_dev' + 'ice_config')