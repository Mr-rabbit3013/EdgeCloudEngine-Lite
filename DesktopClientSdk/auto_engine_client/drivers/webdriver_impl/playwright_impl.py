# -*- coding:utf-8 -*-
from auto_engine_client.drivers._dispatch import _r, _g

_mod = _r(0x04)
PlayWrightContext = _g(_mod, 'PlayWright' + 'Context')
playwright_context = _g(_mod, 'playwright_co' + 'ntext')
find_selector = _g(_mod, 'find_sel' + 'ector')