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

  # 规模压测 S1 N=2 第 3 次重复（F3）
  python -m startup_verify.benchmark --phase e1 --scale-n 2 --scheme S1 --fold 3

报告输出: tests/device_scale_lab/report_*_n*_f*_*.json + 技术方案报告.md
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

from startup_verify.benchmark.config import DEFAULT_BENCHMARK_CONFIG, load_benchmark_config, scale_fold_count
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
    parser.add_argument(
        "--scale-n",
        type=int,
        default=0,
        help="规模子轮：期望 adb 在线设备数 N（1/2/3…），从 adb devices 自动发现",
    )
    parser.add_argument(
        "--scheme",
        default="S1",
        help="方案 ID，与 --scale-n 联用时写入报告名（默认 S1）",
    )
    parser.add_argument(
        "--fold",
        type=int,
        default=0,
        metavar="1-5",
        help="规模子轮重复序号 F1～F5（与 --scale-n 联用；默认 1）",
    )
    parser.add_argument(
        "--deploy-lab",
        action="store_true",
        help="部署实验缺失服务（WSL/Ubuntu、Google AVD、Redroid、Waydroid）",
    )
    parser.add_argument(
        "--preflight",
        action="store_true",
        help="仅检查实验环境（MuMu/Docker/ADB/Appium/WSL/AVD/Redroid）",
    )
    args = parser.parse_args(argv)

    if args.preflight or args.deploy_lab:
        import subprocess
        from pathlib import Path as _Path

        ps1 = _Path(__file__).resolve().parents[1] / "lab_deploy" / "deploy_lab_stack.ps1"
        ps_args = ["powershell", "-ExecutionPolicy", "Bypass", "-File", str(ps1)]
        if args.preflight and not args.deploy_lab:
            ps_args.append("-PreflightOnly")
        if args.deploy_lab:
            ps_args.append("-SkipWaydroid")
        return subprocess.call(ps_args)

    if args.report_only:
        from startup_verify.benchmark.render_report import main as render_main

        return render_main([args.report_only, "-o", str(Path(load_benchmark_config(args.config).output_dir) / "技术方案报告.md")])

    setup_logging()
    scale_n = max(0, int(args.scale_n or 0))
    scale_fold = max(0, int(args.fold or 0))
    if scale_n > 0 and scale_fold <= 0:
        scale_fold = 1
    if scale_fold > 0:
        fold_total = scale_fold_count(load_benchmark_config(args.config).raw)
        if scale_fold < 1 or scale_fold > fold_total:
            parser.error(f"--fold 须在 1～{fold_total}（F1～F{fold_total}）")
    report = load_and_run(
        args.config,
        phase=args.phase,
        scale_n=scale_n,
        scheme_id=str(args.scheme or "S1"),
        scale_fold=scale_fold,
    )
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
