# -*- coding:utf-8 -*-
# Time:2/25/25 AM10:12
# Author:秋田
# FileName:__init__.py
# SoftWare:PyCharm

from auto_engine_client.ext_modules.text_utils_module import save_dump_and_ocr_text, compress_text_files_to_tar
from auto_engine_client.ext_modules.composite_api_module import send_text_by_characters
from auto_engine_client.ext_modules.data_collector_module import collect_node_data_to_csv, collect_node_data_to_dict

__all__ = ['save_dump_and_ocr_text', 'compress_text_files_to_tar', 'send_text_by_characters', 
           'collect_node_data_to_csv', 'collect_node_data_to_dict']
