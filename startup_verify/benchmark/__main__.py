# -*- coding: utf-8 -*-
"""
设备量级与性能调研 — 实验入口。

用法（在 EdgeCloudEngine-Lite 根目录）::

  # 全量实验 E0+E1（默认不启 Docker、不跑 execute-plan）
  python -m startup_verify.benchmark

  # 仅基线 E0
  python -m startup_verify.benchmark --phase e0

  # 容量压测 E1（需 MuMu 在线）
  python -m startup_verify.benchmark --phase e1

  # 部署并探测 Docker Worker（需 benchmark_config.json docker_worker.enabled=true）
  python -m startup_verify.benchmark --phase e2

报告输出: tests/device_scale_lab/report_*.json + 技术方案报告.md
"""
from __future__ import annotations

import argparse
import json
import logging
import sys
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parents[2]
_SDK_ROOT = _REPO_ROOT / "DesktopClientSdk"
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))
if _SDK_ROOT.is_dir() and str(_SDK_ROOT) not in sys.path:
    sys.path.insert(0, str(_SDK_ROOT))

from startup_verify.benchmark.config import DEFAULT_BENCHMARK_CONFIG, load_benchmark_config
from startup_verify.benchmark.run_suite import load_and_run
from startup_verify.log_setup import setup_logging

logger = logging.getLogger(__name__)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="设备量级与性能调研实验（Windows+模拟器）")
    parser.add_argument(
        "--phase",
        choices=("all", "e0", "e1", "e2", "phase0", "phase1", "phase2", "docker"),
        default="all",
        help="实验阶段：e0 基线 / e1 容量 / e2 Docker",
    )
    parser.add_argument(
        "--config",
        default=str(DEFAULT_BENCHMARK_CONFIG),
        help="benchmark_config.json 路径",
    )
    parser.add_argument("--json", action="store_true", help="打印完整报告 JSON")
    parser.add_argument(
        "--report-only",
        metavar="JSON",
        help="仅从已有 JSON 生成技术方案报告 Markdown，不跑实验",
    )
    args = parser.parse_args(argv)

    if args.report_only:
        from startup_verify.benchmark.render_report import main as render_main

        return render_main([args.report_only, "-o", str(Path(load_benchmark_config(args.config).output_dir) / "技术方案报告.md")])

    setup_logging()
    report = load_and_run(args.config, phase=args.phase)
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        scope = report.get("research_scope") or {}
        logger.info("[lab] 完成 suite=%s", report.get("suite"))
        logger.info("[lab] 范围 platform=%s exclusions=%s", scope.get("platform"), scope.get("cost_driven_exclusions"))
        logger.info("[lab] summary keys=%s", list((report.get("summary") or {}).keys()))
        logger.info("[lab] 报告: %s", report.get("report_path"))
        logger.info("[lab] 技术方案: %s", report.get("technical_report_path"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
