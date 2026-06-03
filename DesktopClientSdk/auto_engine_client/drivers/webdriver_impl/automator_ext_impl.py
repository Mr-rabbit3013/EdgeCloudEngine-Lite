# -*- coding:utf-8 -*-
from auto_engine_client.drivers._dispatch import _r, _g

_mod = _r(0x04)
find_dict_by_key_impl = _g(_mod, 'find_dict_by' + '_key_impl')
search_dict_by_child_has_key_impl = _g(_mod, 'search_dict_by_child_h' + 'as_key_impl')