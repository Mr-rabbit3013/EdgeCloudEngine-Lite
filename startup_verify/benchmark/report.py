# -*- coding: utf-8 -*-
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from startup_verify.benchmark.config import BenchmarkConfig


def new_report(cfg: BenchmarkConfig, *, suite: str) -> Dict[str, Any]:
    return {
        "suite": suite,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "research_scope": cfg.research_scope,
        "cost_constraint_notice_zh": (
            "本报告结论仅在 research_scope 范围内有效。"
            "cost_driven_exclusions 所列方案因现有成本未投入而未实测，"
            "不可解读为技术不可行。"
        ),
        "verify_config_path": str(cfg.verify_config_path),
        "benchmark_config_path": str(cfg.path) if getattr(cfg, "path", None) else "",
        "output_dir": str(cfg.output_dir),
        "host": {},
        "experiments": [],
        "summary": {},
    }


def append_experiment(report: Dict[str, Any], experiment: Dict[str, Any]) -> None:
    report.setdefault("experiments", []).append(experiment)


def write_report(report: Dict[str, Any], out_dir: Path, *, name: str) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / name
    path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def write_latest_symlink_copy(report_path: Path, out_dir: Path) -> Path:
    latest = out_dir / "latest_report.json"
    latest.write_text(report_path.read_text(encoding="utf-8"), encoding="utf-8")
    return latest
