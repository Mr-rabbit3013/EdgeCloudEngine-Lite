"""
同城游启动验证 — 主入口（C/S 架构）。

服务端（server/orchestrator.py）：
  - adb connect 设备
  - 生成 verify plan
  - 调度多设备 RPA 任务

客户端（rpa/device_runner.py + concurrency.py）：
  - 每台设备独立 Appium session
  - 进入房间后每 5s OCR 截图，识别是否满 4 人（见 game_config.json）

用法（在 EdgeCloudEngine-Lite 根目录）::

  # 仅打印计划，不执行 Appium
  python -m startup_verify.main --dry-run

  # 4 台设备并行执行
  python -m startup_verify.main --execute-plan

  # 打印配置文件路径
  python -m startup_verify.main --print-config-path
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parents[1]
_SDK_ROOT = _REPO_ROOT / "DesktopClientSdk"
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))
if _SDK_ROOT.is_dir() and str(_SDK_ROOT) not in sys.path:
    sys.path.insert(0, str(_SDK_ROOT))

from startup_verify.log_setup import setup_logging
from startup_verify.runner import run_execute_plan, run_logic_only
from startup_verify.verify_config import CONFIG_FILE_PATH

logger = logging.getLogger(__name__)


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="同城游启动验证（多设备搜索进入游戏）")
    parser.add_argument("--dry-run", action="store_true", help="仅生成计划，不执行 Appium RPA")
    parser.add_argument("--execute-plan", action="store_true", help="按 verify_config.json 在全部设备上执行")
    parser.add_argument("--print-config-path", action="store_true", help="打印配置文件路径后退出")
    parser.add_argument("--config", default=str(CONFIG_FILE_PATH), help="verify_config.json 路径")
    parser.add_argument("--no-adb-connect", action="store_true", help="跳过 adb connect 步骤")
    parser.add_argument("--json", action="store_true", help="以 JSON 输出结果")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    setup_logging()
    config_path = Path(args.config).expanduser().resolve()

    if args.print_config_path:
        print(config_path)
        return 0

    if args.execute_plan:
        result = run_execute_plan(config_path, connect_adb=not args.no_adb_connect)
    elif args.dry_run:
        result = run_logic_only(config_path)
    else:
        parser.print_help()
        return 2

    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        reports = result.get("reports") or []
        if result.get("dry_run"):
            plan = result.get("plan") or {}
            logger.info("dry-run: devices=%s keyword=%s", plan.get("device_count"), plan.get("search_keyword"))
            logger.info("mode summary: %s", plan.get("mode_summary"))
            for job in plan.get("jobs") or []:
                logger.info(
                    "  - %s (%s) appium=%s mode=%s",
                    job.get("device_id"),
                    job.get("label"),
                    job.get("appium_port"),
                    job.get("game_mode"),
                )
        else:
            for item in reports:
                status = "OK" if item.get("ok") else "FAIL"
                logger.info(
                    "[%s] device=%s label=%s mode=%s startup=%s players=%s/%s msg=%s",
                    status,
                    item.get("device_id"),
                    item.get("label"),
                    item.get("game_mode"),
                    (item.get("startup_result") or {}).get("startup_success"),
                    (item.get("startup_result") or {}).get("detected_player_count"),
                    (item.get("startup_result") or {}).get("expected_player_count"),
                    (item.get("startup_result") or {}).get("message") or item.get("error", ""),
                )

    return 0 if result.get("ok") else 1


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception:
        logger.exception("startup_verify.main failed")
        raise
