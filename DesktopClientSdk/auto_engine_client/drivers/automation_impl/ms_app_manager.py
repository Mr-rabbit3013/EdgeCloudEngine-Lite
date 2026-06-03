# -*- coding:utf-8 -*-
from auto_engine_client.drivers._dispatch import _r, _g

_mod = _r(0x03)
get_all_installed_apps = _g(_mod, 'get_all_instal' + 'led_apps')