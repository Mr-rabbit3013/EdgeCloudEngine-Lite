# -*- coding:utf-8 -*-
from auto_engine_client.drivers._dispatch import _r, _g

_mod = _r(0x01)
_a = _g(_mod, 'process_lo' + 'ng_image_with_rapidocr')
_b = _g(_mod, 'process_oc' + 'r_result')
_c = _g(_mod, 'filter_dupl' + 'icate_boxes')

process_long_image_with_rapidocr = _a
process_ocr_result = _b
filter_duplicate_boxes = _c