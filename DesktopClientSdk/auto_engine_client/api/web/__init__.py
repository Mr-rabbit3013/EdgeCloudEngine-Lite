# -*- coding:utf-8 -*-
# Time:4/3/25 PM4:26
# Author:秋田
# @File: __init__.py
# SoftWare:PyCharm
from typing import Literal, Dict, Any

from auto_engine_client.drivers.webdriver_impl.webdriver_impl import engine_webdriver


def get_cookies():
    return engine_webdriver.get_cookies()


def request(method: Literal['GET', 'POST', 'PUT', 'DELETE', 'PATCH'],
            url: str,
            **kwargs) -> Dict[str, Any]:
    return engine_webdriver.request(method, url, **kwargs)
