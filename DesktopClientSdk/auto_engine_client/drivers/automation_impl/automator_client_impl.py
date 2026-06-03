# -*- coding:utf-8 -*-
from auto_engine_client.drivers._dispatch import _r, _g

_mod = _r(0x03)
EngineAutomatorClient = _g(_mod, 'EngineAut' + 'omatorClient')
engine_automator = _g(_mod, 'engine_aut' + 'omator')
find_selector = _g(_mod, 'find_sel' + 'ector')