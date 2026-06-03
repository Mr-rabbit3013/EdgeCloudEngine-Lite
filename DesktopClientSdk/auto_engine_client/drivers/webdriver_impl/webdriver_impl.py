# -*- coding:utf-8 -*-
from auto_engine_client.drivers._dispatch import _r, _g

_mod = _r(0x04)
EngineWebdriverClient = _g(_mod, 'EngineWebdr' + 'iverClient')
engine_webdriver = _g(_mod, 'engine_webdr' + 'iver')