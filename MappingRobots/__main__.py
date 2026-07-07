#!/usr/bin/env python3
"""镜像机器人 3.0 自动化 CLI。"""

from __future__ import annotations

import argparse
import json
import logging
import sys
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parents[1]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))
_SDK_ROOT = _REPO_ROOT / "DesktopClientSdk"
if _SDK_ROOT.is_dir() and str(_SDK_ROOT) not in sys.path:
    sys.path.insert(0, str(_SDK_ROOT))

from MappingRobots.core.case_generator import generate_all_cases
from MappingRobots.core.case_loader import save_cases
from MappingRobots.core.config_manager import ConfigManager
from MappingRobots.core.game_catalog import load_game_profile, load_games_catalog
from MappingRobots.core.mirror_config import load_game_mirror_config
from MappingRobots.runner import build_execution_plan, run_case, run_cases_shared, run_suite
from startup_verify.log_setup import setup_logging

_PACKAGE_DIR = Path(__file__).resolve().parent
DEFAULT_VERIFY_CONFIG = _REPO_ROOT / "MappingRobots" / "config" / "mirror_verify.json"


def _build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="镜像机器人 3.0 多游戏自动化")
    p.add_argument("--game", required=True, help="游戏缩写，如 lzsh")
    p.add_argument("--case", help="逻辑用例 ID，如 lzsh_m1_001")
    p.add_argument(
        "--cases",
        help="多个用例 ID，逗号分隔；与 --shared-run 合用表示 N:1（同一 RPA 局判定多条用例）",
    )
    p.add_argument(
        "--shared-run",
        action="store_true",
        help="多对 1：--cases 中多个 case_id 共享一次 case_run / 同一批 RPA",
    )
    p.add_argument("--suite", help="套件：M1/M2/M3/M4 或 all")
    p.add_argument("--dry-run", action="store_true", help="仅生成计划/预览 INI")
    p.add_argument("--execute", action="store_true", help="执行 RPA + 断言")
    p.add_argument("--config", default=str(DEFAULT_VERIFY_CONFIG), help="mirror_verify.json")
    p.add_argument("--generate-cases", action="store_true", help="从 MirrorRobotConfig 生成 M1-M4 用例 JSON")
    p.add_argument("--list-games", action="store_true", help="列出游戏库（Excel/JSON）")
    p.add_argument("--excel", default=r"C:\Users\ctwl\Downloads\游戏管理库列表.xlsx", help="游戏管理库 Excel")
    p.add_argument("--sync-nav", action="store_true", help="从 areainfo 生成/更新 games/{game}.json 的 nav 配置")
    return p


def _tier_map_from_profile(game_abbr: str) -> dict:
    profile = load_game_profile(game_abbr)
    return {int(k): v for k, v in profile.room_id_to_tier.items()} if profile.room_id_to_tier else profile.tier_to_room_id


def cmd_generate_cases(game_abbr: str) -> Path:
    cfg = ConfigManager(game_abbr).load_baseline()
    tier_map = {}
    try:
        profile = load_game_profile(game_abbr)
        tier_map = profile.room_id_to_tier or {int(v): k for k, v in profile.tier_to_room_id.items()}
    except FileNotFoundError:
        tier_map = {rid: str(rid) for rid in cfg.request_room_ids | cfg.passive_room_ids}

    cases = generate_all_cases(cfg, tier_map)
    for c in cases:
        c.case_id = f"{game_abbr}_{c.case_id}"

    out = _PACKAGE_DIR / "cases" / f"{game_abbr}_m1_m4.json"
    save_cases(cases, out)
    return out


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    setup_logging()
    verify_path = Path(args.config).expanduser().resolve()

    if args.sync_nav:
        from MappingRobots.core.areainfo_client import AreainfoSettings
        from MappingRobots.core.area_catalog import AreaCatalog, export_nav_config_from_areainfo
        from MappingRobots.core.game_catalog import DEFAULT_GAME_CONFIG_DIR, resolve_catalog_appcode

        verify_path = Path(args.config).expanduser().resolve()
        raw = json.loads(verify_path.read_text(encoding="utf-8")) if verify_path.is_file() else {}
        appcode = str(raw.get("app", {}).get("appcode", "")).strip() or resolve_catalog_appcode(
            args.game, excel_path=Path(args.excel) if args.excel else None
        )
        settings = AreainfoSettings.from_dict(raw.get("areainfo"))
        catalog = AreaCatalog.load(appcode=appcode, settings=settings)
        nav_patch = export_nav_config_from_areainfo(catalog)

        game_path = DEFAULT_GAME_CONFIG_DIR / f"{args.game}.json"
        game_raw = json.loads(game_path.read_text(encoding="utf-8")) if game_path.is_file() else {"abbr": args.game}
        game_raw.update(nav_patch)
        game_path.write_text(json.dumps(game_raw, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(f"synced nav -> {game_path}")
        return 0

    if args.list_games:
        excel = Path(args.excel) if args.excel else None
        games = load_games_catalog(excel_path=excel if excel and excel.is_file() else None)
        payload = [{"abbr": g.abbr, "name": g.display_name, "game_id": g.game_id} for g in games]
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 0

    if args.generate_cases:
        out = cmd_generate_cases(args.game)
        print(f"generated: {out}")
        return 0

    execute = bool(args.execute)
    if not execute and not args.dry_run and not args.case and not args.suite:
        print("请指定 --dry-run / --execute / --generate-cases / --list-games")
        return 2

    if args.suite:
        module = "" if args.suite.lower() == "all" else args.suite.upper()
        result = run_suite(
            game_abbr=args.game,
            module=module,
            verify_config_path=verify_path,
            execute=execute,
        )
    elif args.cases and args.shared_run:
        case_ids = [x.strip() for x in args.cases.split(",") if x.strip()]
        result = run_cases_shared(
            game_abbr=args.game,
            case_ids=case_ids,
            verify_config_path=verify_path,
            execute=execute,
        )
    elif args.case:
        result = run_case(
            game_abbr=args.game,
            case_id=args.case,
            verify_config_path=verify_path,
            execute=execute,
        )
    else:
        from MappingRobots.core.case_loader import load_suite

        cases = load_suite(args.game)
        if not cases:
            print(f"无用例，请先: python -m MappingRobots --game {args.game} --generate-cases")
            return 1
        result = build_execution_plan(
            game_abbr=args.game,
            case=cases[0],
            verify_config_path=verify_path,
        )
        result = {"ok": True, "dry_run": True, "plan": result}

    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        if result.get("dry_run"):
            print(json.dumps(result.get("plan") or result, ensure_ascii=False, indent=2))
        else:
            print(
                f"batch_id={result.get('batch_id')} "
                f"case_id={result.get('case_id')} "
                f"case_run_id={result.get('case_run_id')} "
                f"ok={result.get('ok')}"
            )
            if result.get("rpa_exec_ids"):
                print(f"rpa_exec_ids={result.get('rpa_exec_ids')}")
            judgment = result.get("judgment") or {}
            print(judgment.get("message", ""))
            if result.get("execution_manifest"):
                print(f"manifest={result.get('execution_manifest')}")

    return 0 if result.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
