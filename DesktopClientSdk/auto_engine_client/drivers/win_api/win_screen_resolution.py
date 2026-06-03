# -*- coding:utf-8 -*-
from auto_engine_client.drivers._dispatch import _r, _g

_mod = _r(0x05)
WinConfig = _g(_mod, 'WinCon' + 'fig')
win_config = _g(_mod, 'win_con' + 'fig')
split_window_app_window = _g(_mod, 'split_window_ap' + 'p_window')
maximize_window = _g(_mod, 'maximize_win' + 'dow')
find_windows_by_keyword = _g(_mod, 'find_windows_by' + '_keyword')