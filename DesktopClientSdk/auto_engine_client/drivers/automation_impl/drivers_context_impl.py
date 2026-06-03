# -*- coding:utf-8 -*-
from auto_engine_client.drivers._dispatch import _r, _g

_mod = _r(0x03)
UiAutoDumpService = _g(_mod, 'UiAutoDump' + 'Service')
automator_context_service = _g(_mod, 'automator_context' + '_service')