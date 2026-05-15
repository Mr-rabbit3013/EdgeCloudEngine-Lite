# -*- coding: utf-8 -*-
"""
微信视频号水军助手 — 示例入口：**逻辑 + 移动端 RPA 串联**。

与 ``tests/android_remote_engine_mount_sample_test.py`` 一致：
先插入 ``DesktopClientSdk`` 到 ``sys.path``，再使用 ``ensure_appium_environment``、``init_appium``、
``start_app``、``dump`` / ``snapshot``、分辨率日志。

用法（在仓库根 ``EdgeCloudEngine-Lite`` 下执行）::

  # 默认：真机 RPA — 打开微信 → 尝试进入视频号 → 导出 UI XML/截图（用于配 XPath）
  python wechat_channel_live/example_usage.py

  # 或模块方式
  python -m wechat_channel_live.example_usage

  # 仅算法演示，不启动 Appium / 不打开微信
  python -m wechat_channel_live.example_usage --dry-run

  # 在默认 RPA 流程之后，再执行行为 A 的 Appium 计划（需先在 WeChatLiveUIConfig 配好控件 hint）
  python -m wechat_channel_live.example_usage --execute-plan

环境变量：APPIUM_HOST、APPIUM_PORT、ANDROID_DEVICE_ID；可选 ``tests/auto_engine_appium_config.json``。
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
# ---------------------------------------------------------------------------
# 与 android_remote_engine_mount_sample_test.py 相同：优先插入 DesktopClientSdk
# ---------------------------------------------------------------------------
_THIS = Path(__file__).resolve()
_REPO_ROOT = _THIS.parent.parent
_SDK_ROOT = _REPO_ROOT / "DesktopClientSdk"
if _SDK_ROOT.is_dir() and str(_SDK_ROOT) not in sys.path:
    sys.path.insert(0, str(_SDK_ROOT))
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

_ARTIFACT_SUBDIR = "wechat_channel_live_demo"


def _run_logic_only() -> dict:
    """无 Appium：需求评分 + 账号池 + 行为 A 计划打印。"""
    from wechat_channel_live.account_pool import AccountPool
    from wechat_channel_live.behavior_a import BehaviorAActionKind, BehaviorAEngine, sample_speak_interval_sec
    from wechat_channel_live.config import BehaviorAConfig, DemandScoreConfig
    from wechat_channel_live.demand_scoring import compute_demand_score
    from wechat_channel_live.interfaces import LiveMetricsSnapshot
    from wechat_channel_live.models import AccountHealth, AccountRuntimeSnapshot, BehaviorAContext, LiveRoomRuntimeSnapshot

    metrics = LiveMetricsSnapshot(
        room_id="room_demo",
        avg_online_users=28.0,
        comments_5m=3,
        likes_5m=1,
        comment_rate=0.001,
        like_rate=0.0008,
    )
    score = compute_demand_score(metrics, DemandScoreConfig())
    print("demand_score", round(score, 2))

    pool = AccountPool()
    pool.upsert(
        AccountRuntimeSnapshot(
            account_id="acc_1",
            health=AccountHealth.NORMAL,
            room_enter_count=6,
            already_following_anchor=False,
            seconds_since_last_message_global=30.0,
        )
    )
    print("available", [e.snapshot.account_id for e in pool.available_for_assign()])

    cfg = BehaviorAConfig(min_demand_score_to_act=20.0, danmu_density_threshold=0.0)
    engine = BehaviorAEngine(cfg)
    ctx = BehaviorAContext(
        room=LiveRoomRuntimeSnapshot(
            room_id="room_demo",
            demand_score=score,
            danmu_density_metric=0.02,
            like_rate_5m=0.0,
        ),
        account=pool.entries[0].snapshot,
    )
    plans = []
    for i in range(5):
        plan = engine.maybe_plan(ctx, higher_priority_pending=False)
        print("plan", i, plan.action, plan.text, plan.reason_trace, round(plan.delay_before_execute_sec, 2))
        plans.append(
            {
                "i": i,
                "action": plan.action.value,
                "text": plan.text,
                "reason": plan.reason_trace,
                "delay": plan.delay_before_execute_sec,
            }
        )
        if plan.action == BehaviorAActionKind.TEXT_COMMENT and plan.text:
            engine.confirm_text_used(ctx.room.room_id, plan.text)
    print("next_interval_sec", round(sample_speak_interval_sec(cfg), 1))
    return {"dry_run": True, "demand_score": score, "plans": plans}


def _run_rpa_and_logic(out_dir: Path, execute_plan: bool) -> dict:
    """真机：bootstrap → 导航 → UI 采集 → 可选行为 A 执行。"""
    from auto_engine_client.api.appium.automator import get_display_height, get_display_width
    from auto_engine_client.cloud_engine_context import logger

    from wechat_channel_live.rpa.appium_bootstrap import bootstrap_appium_for_wechat, shutdown_appium_session
    from wechat_channel_live.rpa.ui_capture import capture_screen_and_hierarchy
    from wechat_channel_live.rpa.wechat_channels_nav import WeChatChannelsNav
    from wechat_channel_live.rpa.wechat_live_ui_config import WeChatLiveUIConfig

    ui = WeChatLiveUIConfig()
    device = os.environ.get("ANDROID_DEVICE_ID", "")

    report: dict = {"rpa": True, "execute_plan": execute_plan, "artifacts": None, "behavior_a": None}

    bootstrap_appium_for_wechat(ui)
    exit(0)
    try:
        from auto_engine_client.api.appium.automator import engine_appium

        try:
            w, h = get_display_width(), get_display_height()
            logger.info("wechat_channel_live demo display=%sx%s (同 android_remote_engine_mount_sample_test)", w, h)
        except Exception as e:
            logger.warning("get_display_* failed: %s", e)

        nav = WeChatChannelsNav(ui, engine_appium.driver)
        nav_ok = nav.goto_channels_live_default_path()
        report["navigation_ok"] = nav_ok

        out_dir.mkdir(parents=True, exist_ok=True)
        meta = capture_screen_and_hierarchy(
            out_dir,
            prefix="wechat_channel_live_demo",
            device_id=device,
        )
        report["artifacts"] = meta
        logger.info("UI 已导出: %s — 请在其中检索控件属性并填入 WeChatLiveUIConfig", meta.get("dump_xml"))

        # --- 逻辑层：指标占位 + 行为 A 计划（与 dry-run 同源公式）---
        from wechat_channel_live.account_pool import AccountPool
        from wechat_channel_live.behavior_a import BehaviorAActionKind, BehaviorAEngine
        from wechat_channel_live.config import BehaviorAConfig, DemandScoreConfig
        from wechat_channel_live.demand_scoring import compute_demand_score
        from wechat_channel_live.collector_channel_metrics import fetch_live_metrics_placeholder
        from wechat_channel_live.models import AccountHealth, AccountRuntimeSnapshot, BehaviorAContext, LiveRoomRuntimeSnapshot

        metrics = fetch_live_metrics_placeholder("room_live")
        report["metrics_note"] = (
            "PLACEHOLDER: collector_channel_metrics.fetch_live_metrics_placeholder 未接视频号助手数据大屏；"
            "接入后替换为真实 LiveMetricsSnapshot。"
        )
        score = compute_demand_score(metrics, DemandScoreConfig())
        report["demand_score"] = score

        pool = AccountPool()
        pool.upsert(
            AccountRuntimeSnapshot(
                account_id=device or "acc_1",
                health=AccountHealth.NORMAL,
                room_enter_count=6,
                already_following_anchor=False,
                seconds_since_last_message_global=30.0,
            )
        )
        cfg = BehaviorAConfig(min_demand_score_to_act=0.0, danmu_density_threshold=0.0)
        engine = BehaviorAEngine(cfg)
        ctx = BehaviorAContext(
            room=LiveRoomRuntimeSnapshot(
                room_id="room_live",
                demand_score=score,
                danmu_density_metric=0.0,
                like_rate_5m=0.0,
            ),
            account=pool.entries[0].snapshot,
        )
        plan = engine.maybe_plan(ctx, higher_priority_pending=False)
        report["behavior_a"] = {
            "action": plan.action.value,
            "text": plan.text,
            "reason": plan.reason_trace,
            "delay": plan.delay_before_execute_sec,
        }

        if execute_plan:
            has_ui = bool(ui.live_comment_edit_hint or ui.live_like_text_or_desc)
            if not has_ui:
                report["behavior_a_exec"] = (
                    "SKIPPED: [PLACEHOLDER] 未配置 WeChatLiveUIConfig.live_comment_edit_hint / "
                    "live_like_text_or_desc，无法安全点击。已导出 UI 文件供你补全配置后重试 --execute-plan。"
                )
            else:
                from wechat_channel_live.rpa.appium_behavior_executor import AppiumBehaviorAExecutor, execute_behavior_a_plan

                executor = AppiumBehaviorAExecutor(ui=ui, nav=nav)
                ok = execute_behavior_a_plan(
                    executor,
                    plan,
                    room_id="room_live",
                    account_id=device or "acc_1",
                    delay=True,
                )
                report["behavior_a_exec"] = {"ok": ok, "plan_action": plan.action.value}
                if plan.action == BehaviorAActionKind.TEXT_COMMENT and plan.text:
                    engine.confirm_text_used(ctx.room.room_id, plan.text)
        else:
            report["behavior_a_exec"] = (
                "SKIPPED: 默认不执行点击/发评（避免误操作）。需要时请加参数 --execute-plan 并配置 WeChatLiveUIConfig。"
            )

    finally:
        shutdown_appium_session()

    report_path = out_dir / "wechat_channel_live_demo_report.json"
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print("report written:", report_path)
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description="微信视频号水军助手 demo（RPA + 逻辑）")
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="仅跑算法与计划打印，不启动 Appium、不打开微信",
    )
    parser.add_argument(
        "--execute-plan",
        action="store_true",
        help="在 RPA 流程后执行行为 A 的 Appium 操作（需配置 WeChatLiveUIConfig 控件 hint）",
    )
    parser.add_argument(
        "--artifact-dir",
        type=str,
        default="",
        help=f"UI 输出目录，默认 <repo>/tests/{_ARTIFACT_SUBDIR}/",
    )
    args = parser.parse_args()

    if args.dry_run:
        _run_logic_only()
        return

    out = Path(args.artifact_dir) if args.artifact_dir else _REPO_ROOT / "tests" / _ARTIFACT_SUBDIR
    _run_rpa_and_logic(out, execute_plan=args.execute_plan)


if __name__ == "__main__":
    try:
        main()
    except Exception:
        try:
            from auto_engine_client.cloud_engine_context import logger

            logger.exception("wechat_channel_live.example_usage failed")
        except Exception:
            import traceback

            traceback.print_exc()
        raise
