# -*- coding:utf-8 -*-
from auto_engine_client.drivers._dispatch import _r, _g

_mod = _r(0x04)
PlaywrightRequest = _g(_mod, 'PlaywrightR' + 'equest')
send_request = _g(_mod, 'send_req' + 'uest')