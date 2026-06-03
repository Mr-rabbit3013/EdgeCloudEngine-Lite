# -*- coding:utf-8 -*-
import importlib as _il
import base64 as _b64

# 通过编码的模块路径间接加载，防止直接跳转到源码
_ENTRIES = {
    0x01: b'YXV0b19lbmdpbmVfY2xpZW50LmRyaXZlcnMuX2ludGVybmFsLm9jcg==',
    0x02: b'YXV0b19lbmdpbmVfY2xpZW50LmRyaXZlcnMuX2ludGVybmFsLmFwcGl1bQ==',
    0x03: b'YXV0b19lbmdpbmVfY2xpZW50LmRyaXZlcnMuX2ludGVybmFsLmF1dG9tYXRpb24=',
    0x04: b'YXV0b19lbmdpbmVfY2xpZW50LmRyaXZlcnMuX2ludGVybmFsLndlYmRyaXZlcg==',
    0x05: b'YXV0b19lbmdpbmVfY2xpZW50LmRyaXZlcnMuX2ludGVybmFsLndpbl9hcGk=',
}


def _r(idx: int):
    return _il.import_module(_b64.b64decode(_ENTRIES[idx]).decode('utf-8'))


def _g(obj, name: str):
    n0, n1 = name[:len(name)//2], name[len(name)//2:]
    return getattr(obj, n0 + n1)