from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional

from MappingRobots.core.execution_ids import new_batch_id, new_case_run_id, new_rpa_exec_id


@dataclass
class RpaExecutionRecord:
    """一条 RPA 执行（通常对应一台设备的一次 flow）。"""

    rpa_exec_id: str
    case_run_id: str
    case_ids: List[str]
    device: str
    device_id: str = ""
    account: str = ""
    room_id: int = 0
    status: str = "pending"
    report: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class CaseRunRecord:
    """一次用例执行，可关联 1 个或多个 case_id（支持多对 1）。"""

    case_run_id: str
    case_ids: List[str]
    batch_id: str = ""
    title: str = ""
    rpa_exec_ids: List[str] = field(default_factory=list)
    judgment_ids: List[str] = field(default_factory=list)
    relationship: str = "1:N"
    status: str = "pending"

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class BatchRecord:
    """批次：一次 CLI/suite 调度，可包含多个 case_run（1 批次 : N 用例）。"""

    batch_id: str
    game_abbr: str
    case_run_ids: List[str] = field(default_factory=list)
    relationship_note: str = "1 batch : N case_runs"

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


class ExecutionStore:
    """持久化 batch / case_run / rpa_exec 关系，支持 1:N 与 N:1 查询。"""

    def __init__(self, root: Path) -> None:
        self.root = root
        self.root.mkdir(parents=True, exist_ok=True)
        self._batch: Optional[BatchRecord] = None
        self._case_runs: Dict[str, CaseRunRecord] = {}
        self._rpa_execs: Dict[str, RpaExecutionRecord] = {}

    @classmethod
    def for_game(cls, game_abbr: str, batch_id: Optional[str] = None, *, base: Path) -> "ExecutionStore":
        bid = batch_id or new_batch_id()
        root = base / game_abbr / bid
        store = cls(root)
        store._batch = BatchRecord(batch_id=bid, game_abbr=game_abbr)
        return store

    @property
    def batch_id(self) -> str:
        if not self._batch:
            raise RuntimeError("batch 未初始化")
        return self._batch.batch_id

    def begin_case_run(
        self,
        case_ids: List[str],
        *,
        title: str = "",
        relationship: str = "1:N",
    ) -> CaseRunRecord:
        if not case_ids:
            raise ValueError("case_ids 不能为空")
        primary = case_ids[0]
        cr_id = new_case_run_id(primary, self.batch_id)
        rec = CaseRunRecord(
            case_run_id=cr_id,
            case_ids=list(case_ids),
            batch_id=self.batch_id,
            title=title,
            relationship=relationship,
        )
        self._case_runs[cr_id] = rec
        if self._batch:
            self._batch.case_run_ids.append(cr_id)
        return rec

    def register_rpa_exec(
        self,
        case_run: CaseRunRecord,
        *,
        device: str,
        device_id: str,
        account: str,
        room_id: int,
        seq: int = 0,
    ) -> RpaExecutionRecord:
        rid = new_rpa_exec_id(case_run_id=case_run.case_run_id, device=device, seq=seq)
        rec = RpaExecutionRecord(
            rpa_exec_id=rid,
            case_run_id=case_run.case_run_id,
            case_ids=list(case_run.case_ids),
            device=device,
            device_id=device_id,
            account=account,
            room_id=room_id,
            status="running",
        )
        self._rpa_execs[rid] = rec
        case_run.rpa_exec_ids.append(rid)
        return rec

    def finish_rpa_exec(self, rpa_exec_id: str, report: Dict[str, Any], *, ok: bool) -> None:
        rec = self._rpa_execs[rpa_exec_id]
        rec.report = report
        rec.status = "passed" if ok else "failed"

    def attach_judgment(self, case_run_id: str, judgment_id: str) -> None:
        self._case_runs[case_run_id].judgment_ids.append(judgment_id)

    def finish_case_run(self, case_run_id: str, *, ok: bool) -> None:
        self._case_runs[case_run_id].status = "passed" if ok else "failed"

    def save(self) -> Path:
        manifest = {
            "batch": self._batch.to_dict() if self._batch else {},
            "case_runs": [cr.to_dict() for cr in self._case_runs.values()],
            "rpa_executions": [r.to_dict() for r in self._rpa_execs.values()],
            "indexes": self._build_indexes(),
        }
        path = self.root / "execution_manifest.json"
        path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
        return path

    def _build_indexes(self) -> Dict[str, Any]:
        case_to_runs: Dict[str, List[str]] = {}
        case_to_rpa: Dict[str, List[str]] = {}
        run_to_cases: Dict[str, List[str]] = {}
        rpa_to_cases: Dict[str, List[str]] = {}

        for cr in self._case_runs.values():
            run_to_cases[cr.case_run_id] = list(cr.case_ids)
            for cid in cr.case_ids:
                case_to_runs.setdefault(cid, []).append(cr.case_run_id)
                case_to_rpa.setdefault(cid, []).extend(cr.rpa_exec_ids)

        for rpa in self._rpa_execs.values():
            rpa_to_cases[rpa.rpa_exec_id] = list(rpa.case_ids)

        return {
            "case_id_to_case_run_ids": case_to_runs,
            "case_id_to_rpa_exec_ids": case_to_rpa,
            "case_run_id_to_case_ids": run_to_cases,
            "rpa_exec_id_to_case_ids": rpa_to_cases,
        }

    def lookup_by_case_id(self, case_id: str) -> Dict[str, Any]:
        idx = self._build_indexes()
        return {
            "case_id": case_id,
            "case_run_ids": idx["case_id_to_case_run_ids"].get(case_id, []),
            "rpa_exec_ids": idx["case_id_to_rpa_exec_ids"].get(case_id, []),
        }
