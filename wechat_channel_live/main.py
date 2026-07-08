# -*- coding: utf-8 -*-

"""

微信视频号水军助手 — 服务入口：Redis 直播间监测 + 调度 + 可选真机 RPA。



每 5 分钟从 Redis ``auto_live:live_rooms`` 拉取在线直播间，结合 ``auto_live:live_metrics``

指标打分，再调用调度引擎分配账号任务。Android 设备在配置文件中批量声明，无需命令行传参。



用法（在仓库根 ``EdgeCloudEngine-Lite`` 下）::



  # 单次：从 Redis 发现直播间 → 打分 → 调度（不启动 Appium）

  python -m wechat_channel_live.main --dry-run



  # 持续每 5 分钟监测 Redis 并调度

  python -m wechat_channel_live.main --scheduler-loop --dry-run



  # 真机：按 scheduling_config.json 中 devices[] 逐台或并发执行

  python -m wechat_channel_live.main --scheduler-loop --execute-plan



  # 打印唯一配置文件路径

  python -m wechat_channel_live.main --print-config-path



所有设备、账号、Redis 连接均配置在 ``wechat_channel_live/scheduling_config.json``。

可选环境变量 ``WECHAT_SCHEDULING_CONFIG`` 指向其他路径。

"""

from __future__ import annotations



import argparse

import json

import logging

import sys

from pathlib import Path

from typing import Any, Dict, List, Optional



logger = logging.getLogger(__name__)



_THIS = Path(__file__).resolve()

_REPO_ROOT = _THIS.parent.parent

_SDK_ROOT = _REPO_ROOT / "DesktopClientSdk"

if _SDK_ROOT.is_dir() and str(_SDK_ROOT) not in sys.path:

    sys.path.insert(0, str(_SDK_ROOT))

if str(_REPO_ROOT) not in sys.path:

    sys.path.insert(0, str(_REPO_ROOT))



_ARTIFACT_SUBDIR = "wechat_channel_live_artifacts"



from wechat_channel_live.log_setup import setup_logging

from wechat_channel_live.scheduling_config import (  # noqa: E402

    CONFIG_FILE_PATH,

    SchedulingConfig,

    build_rpa_concurrency_config,

    build_scheduler_loop_config,

    load_scheduling_config,

    require_devices,

)

from wechat_channel_live.scheduler_runner import (  # noqa: E402

    run_logic_only,

    run_scheduler_loop,

    run_scheduling_core,

)





def _resolve_participation_gates(
    core: Dict[str, Any],
    *,
    cycle_index: Optional[int] = None,
) -> List[dict]:
    """主进程内统一 P 掷骰并输出汇总（在启动 Appium 之前）。"""
    from wechat_channel_live.scheduler_runner import log_participation_gates_for_assignments

    cycle = core.get("cycle")
    if cycle is None or not getattr(cycle, "assignments", None):
        return []
    return log_participation_gates_for_assignments(
        cycle.assignments,
        cycle_index=cycle_index,
    )



def _execute_rpa_on_devices(

    cfg: SchedulingConfig,

    core: Dict[str, Any],

    out_dir: Path,

    *,

    execute_plan: bool,

    config_path: str = "",

    participation_gates: Optional[List[dict]] = None,

) -> List[dict]:

    from wechat_channel_live.account_policy_enforcement import apply_policy_events_to_pool
    from wechat_channel_live.rpa.concurrency import run_devices_for_cycle

    from wechat_channel_live.rpa.device_runner import build_device_rpa_jobs, run_rpa_on_device

    from wechat_channel_live.scheduling_config import build_account_policy_config



    rpa_cfg = build_rpa_concurrency_config(cfg)

    devices = require_devices(cfg)

    policy = build_account_policy_config(cfg)

    pool = core.get("pool")



    if rpa_cfg.concurrent_devices and len(devices) > 1:

        jobs = build_device_rpa_jobs(

            cfg,

            core,

            out_dir,

            execute_plan=execute_plan,

            config_path=config_path,

            participation_gates=participation_gates,

        )

        reports = run_devices_for_cycle(cfg, jobs, rpa_cfg)

        if pool is not None:

            for report in reports:

                apply_policy_events_to_pool(

                    pool,

                    policy,

                    report.get("account_policy_events") or [],

                )

        return reports



    reports: List[dict] = []

    for index, device in enumerate(devices):

        logger.info("[调度决策][RPA] 设备 %s，绑定账号 %s", device.device_id, device.account_ids)

        reports.append(

            run_rpa_on_device(

                device,

                cfg,

                core,

                out_dir,

                execute_plan=execute_plan,

                rpa_cfg=rpa_cfg,

                startup_delay_sec=float(index) * rpa_cfg.device_startup_stagger_sec,

                participation_gates=participation_gates,

            )

        )

    return reports





def run_rpa_for_cycle(

    cfg: SchedulingConfig,

    core: Dict[str, Any],

    out_dir: Path,

    *,

    execute_plan: bool,

    cycle_index: int = 0,

    config_path: str = "",

) -> dict:

    """对单轮调度结果在各设备上执行真机 RPA。"""

    cycle_out = out_dir / f"cycle_{cycle_index:04d}"

    cycle_out.mkdir(parents=True, exist_ok=True)

    report: dict = {"cycle_index": cycle_index, "devices": [], "participation_gates": []}



    rpa_cfg = build_rpa_concurrency_config(cfg)

    logger.info(

        "[调度决策][RPA] 周期 #%d 开始 P 掷骰并执行 RPA（concurrent=%s）",

        cycle_index,

        rpa_cfg.concurrent_devices,

    )

    participation_gates = _resolve_participation_gates(core, cycle_index=cycle_index)



    device_reports = _execute_rpa_on_devices(

        cfg,

        core,

        cycle_out,

        execute_plan=execute_plan,

        config_path=config_path,

        participation_gates=participation_gates or None,

    )

    report["devices"] = device_reports

    report["participation_gates"] = participation_gates

    from wechat_channel_live.behavior_planning import log_cycle_behavior_summary

    if device_reports:
        log_cycle_behavior_summary(device_reports)

    logger.info(
        "[调度决策][RPA] 周期 #%d 完成 devices=%d assignments=%d",
        cycle_index,
        len(device_reports),
        len(getattr(core.get("cycle"), "assignments", None) or []),
    )

    report_path = cycle_out / "rpa_report.json"

    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    return report





def run_rpa_and_scheduling(

    cfg: SchedulingConfig,

    out_dir: Path,

    *,

    execute_plan: bool,

    config_path: str = "",

) -> dict:

    require_devices(cfg)



    core = run_scheduling_core(cfg)

    report: dict = {

        "rpa": True,

        "execute_plan": execute_plan,

        "scheduling": core["scheduling"],

        "room_demand_scores": core["room_demand_scores"],

        "devices": [],

    }



    out_dir.mkdir(parents=True, exist_ok=True)

    participation_gates = _resolve_participation_gates(core)

    device_reports = _execute_rpa_on_devices(

        cfg,

        core,

        out_dir,

        execute_plan=execute_plan,

        config_path=config_path,

        participation_gates=participation_gates or None,

    )

    report["devices"] = device_reports

    report["participation_gates"] = participation_gates

    from wechat_channel_live.behavior_planning import log_cycle_behavior_summary

    if device_reports:
        log_cycle_behavior_summary(device_reports)

    report_path = out_dir / "scheduling_report.json"

    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    logger.info("报告已写入: %s", report_path)

    return report





def main() -> None:

    parser = argparse.ArgumentParser(description="微信视频号水军助手：Redis 监测 + 调度 + RPA")

    parser.add_argument("--dry-run", action="store_true", help="仅调度与行为计划，不启动 Appium")

    parser.add_argument(

        "--execute-plan",

        action="store_true",

        help="真机流程后对各设备上的调度分配执行行为 A（需配置控件 hint）",

    )

    parser.add_argument(

        "--config",

        type=str,

        default="",

        help=f"覆盖默认配置文件路径（默认 {CONFIG_FILE_PATH}）",

    )

    parser.add_argument(

        "--artifact-dir",

        type=str,

        default="",

        help=f"UI 输出目录，默认 <repo>/tests/{_ARTIFACT_SUBDIR}/",

    )

    parser.add_argument(

        "--scheduler-loop",

        action="store_true",

        help="持续每 5 分钟从 Redis 监测直播间、打分并调度（Ctrl+C 退出）",

    )

    parser.add_argument(

        "--interval-sec",

        type=float,

        default=0.0,

        help="调度循环间隔秒数，默认 300（5 分钟）",

    )

    parser.add_argument(

        "--max-cycles",

        type=int,

        default=0,

        help="调度循环最多执行轮数，0 表示无限",

    )

    parser.add_argument(

        "--report-dir",

        type=str,

        default="",

        help="调度循环每轮 JSON 报告输出目录",

    )

    parser.add_argument(

        "--print-config-path",

        action="store_true",

        help="打印唯一配置文件路径后退出",

    )

    parser.add_argument(

        "--list-accounts",

        action="store_true",

        help="打印账号管理视图（JSON）后退出",

    )

    parser.add_argument(
        "--log-dir",
        type=str,
        default="",
        help="调度日志本地目录（默认 <仓库>/logs/wechat_channel_live，按天生成 wechat_channel_live_YYYY-MM-DD.log）",
    )

    parser.add_argument(
        "--no-log-file",
        action="store_true",
        help="仅控制台输出，不写本地日志文件",
    )

    args = parser.parse_args()



    setup_logging(
        log_dir=args.log_dir or None,
        file_logging=not args.no_log_file,
    )



    if args.print_config_path:

        logger.info("配置文件路径: %s", CONFIG_FILE_PATH.resolve())

        return



    config_path = args.config or ""

    cfg = load_scheduling_config(config_path or None)



    if args.list_accounts:

        from wechat_channel_live.account_management import account_management_views_as_dicts, build_account_management_views
        from wechat_channel_live.scheduler_runner import build_account_pool

        pool = build_account_pool(cfg)
        views = build_account_management_views(pool, cfg)
        print(json.dumps(account_management_views_as_dicts(views), ensure_ascii=False, indent=2))

        return



    loop_cfg = build_scheduler_loop_config(cfg)

    interval_sec = args.interval_sec if args.interval_sec > 0 else loop_cfg.interval_sec

    max_cycles = args.max_cycles if args.max_cycles > 0 else None

    report_dir = Path(args.report_dir).expanduser() if args.report_dir else None



    if args.scheduler_loop:

        artifact_base = (

            Path(args.artifact_dir).expanduser()

            if args.artifact_dir

            else _REPO_ROOT / "tests" / _ARTIFACT_SUBDIR

        )



        def _after_cycle(

            loop_cfg: SchedulingConfig,

            _report: dict,

            core: dict,

            cycle_index: int,

        ) -> None:

            if args.dry_run:

                return

            run_rpa_for_cycle(

                loop_cfg,

                core,

                artifact_base,

                execute_plan=args.execute_plan,

                cycle_index=cycle_index,

                config_path=config_path,

            )



        run_scheduler_loop(

            cfg,

            interval_sec=interval_sec,

            max_cycles=max_cycles,

            report_dir=report_dir,

            on_cycle_complete=_after_cycle if not args.dry_run else None,

        )

        return



    if args.dry_run:

        run_logic_only(cfg)

        return



    out = Path(args.artifact_dir) if args.artifact_dir else _REPO_ROOT / "tests" / _ARTIFACT_SUBDIR

    run_rpa_and_scheduling(cfg, out, execute_plan=args.execute_plan, config_path=config_path)





if __name__ == "__main__":

    try:

        main()

    except Exception:

        try:

            from auto_engine_client.cloud_engine_context import logger as engine_logger



            engine_logger.exception("wechat_channel_live.main failed")

        except Exception:

            import traceback



            traceback.print_exc()

        raise

