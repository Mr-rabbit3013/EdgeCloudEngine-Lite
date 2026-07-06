from __future__ import annotations

import uuid
from datetime import datetime
from enum import Enum
from typing import List


class IdPrefix(str, Enum):
    BATCH = "batch"
    CASE_RUN = "cr"
    RPA_EXEC = "rpa"
    JUDGMENT = "jdgm"


def _stamp() -> str:
    return datetime.now().strftime("%Y%m%d_%H%M%S")


def _short_uuid() -> str:
    return uuid.uuid4().hex[:8]


def new_batch_id() -> str:
    """一次套件/批次调度 ID（多用例可共享，多对 1 的容器）。"""
    return f"{IdPrefix.BATCH.value}_{_stamp()}_{_short_uuid()}"


def new_case_run_id(case_id: str, batch_id: str = "") -> str:
    """单次用例执行 ID（逻辑用例 → 一次跑测）。"""
    safe = case_id.replace(" ", "_")
    suffix = _short_uuid()
    if batch_id:
        return f"{IdPrefix.CASE_RUN.value}_{safe}_{suffix}"
    return f"{IdPrefix.CASE_RUN.value}_{safe}_{_stamp()}_{suffix}"


def new_rpa_exec_id(*, case_run_id: str, device: str, seq: int = 0) -> str:
    """单条 RPA 执行 ID（通常 1 用例 : N 设备 = N 个 rpa_exec_id）。"""
    dev = device.replace(":", "_").replace("/", "_")
    return f"{IdPrefix.RPA_EXEC.value}_{dev}_{_short_uuid()}_{seq:02d}"


def new_judgment_id(case_run_id: str) -> str:
    """判定记录 ID（规则引擎或大模型各一条）。"""
    return f"{IdPrefix.JUDGMENT.value}_{case_run_id}_{_short_uuid()}"
