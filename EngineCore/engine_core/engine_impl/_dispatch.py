# -*- coding:utf-8 -*-
import importlib as _il
import base64 as _b64

_CTX = {
    0x01: b'ZW5naW5lX2NvcmUuZW5naW5lX2ltcGwuX2ludGVybmFs',
    0x02: b'ZW5naW5lX2NvcmUuZW5naW5lX2ltcGwuYmVhbnMuX2ludGVybmFs',
    0x03: b'ZW5naW5lX2NvcmUuZW5naW5lX2ltcGwuZHJpdmVycy5faW50ZXJuYWw=',
    0x04: b'ZW5naW5lX2NvcmUuZW5naW5lX2ltcGwuZHJpdmVycy5faW50ZXJuYWwuZHJpdmVyX29ic2VydmF0Ymxl',
    0x05: b'ZW5naW5lX2NvcmUuZW5naW5lX2ltcGwuZ2VuZXJhdGVkLl9pbnRlcm5hbA==',
}


def _r(idx: int):
    return _il.import_module(_b64.b64decode(_CTX[idx]).decode('utf-8'))


def _g(obj, name: str):
    n0, n1 = name[:len(name)//2], name[len(name)//2:]
    return getattr(obj, n0 + n1)