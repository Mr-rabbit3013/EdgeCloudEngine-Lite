from __future__ import annotations

import json
import logging
from concurrent.futures import ProcessPoolExecutor, as_completed
from dataclasses import asdict
from pathlib import Path
from typing import Any, Dict, List, Optional

from MappingRobots.core.case_loader import load_case, load_suite
from MappingRobots.core.config_manager import ConfigManager
from MappingRobots.core.execution_store import CaseRunRecord, ExecutionStore
from MappingRobots.core.areainfo_client import AreainfoSettings
from MappingRobots.core.area_catalog import AreaCatalog, preview_nav_for_case
from MappingRobots.core.game_catalog import load_game_profile, resolve_catalog_appcode
from MappingRobots.core.judgment import JudgmentRecord, judge_case_run, load_judgment_settings
from MappingRobots.core.models import MirrorCase
from MappingRobots.core.ocr_client import load_ocr_settings
from MappingRobots.rpa.device_job import MirrorDeviceJob, run_mirror_device_job

logger = logging.getLogger(__name__)

_PACKAGE_DIR = Path(__file__).resolve().parents[1]
_REPO_ROOT = _PACKAGE_DIR.parent
_REPORTS_ROOT = _PACKAGE_DIR / "reports"


def _load_verify_config(path: Path):
    from startup_verify.verify_config import load_verify_config

    return load_verify_config(str(path))


def _device_map(cfg) -> Dict[str, Any]:
    return {d.label or d.device_id: d for d in cfg.devices}


def _load_mirror_raw_config(path: Path) -> Dict[str, Any]:
    if not path.is_file():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def _areainfo_settings_from_verify(path: Path) -> AreainfoSettings:
    return AreainfoSettings.from_dict(_load_mirror_raw_config(path).get("areainfo"))


def _load_area_catalog_for_game(game_abbr: str, verify_config_path: Path) -> AreaCatalog:
    raw_cfg = _load_mirror_raw_config(verify_config_path)
    mirror_cfg = raw_cfg.get("mirror") or {}
    excel_path = mirror_cfg.get("games_catalog_excel") or ""
    appcode = str(raw_cfg.get("app", {}).get("appcode", "")).strip()
    if not appcode:
        appcode = resolve_catalog_appcode(game_abbr, excel_path=Path(excel_path) if excel_path else None)
    settings = _areainfo_settings_from_verify(verify_config_path)
    catalog = AreaCatalog.load(appcode=appcode, settings=settings)
    logger.info(
        "[areainfo] game=%s appcode=%s halls=%s rooms=%s",
        game_abbr,
        appcode,
        len(catalog.halls),
        len(catalog.rooms),
    )
    return catalog


def _nav_config_from_verify(path: Path) -> Dict[str, Any]:
    raw = _load_mirror_raw_config(path).get("nav")
    return raw if isinstance(raw, dict) else {}


def _ocr_settings_from_verify(path: Path):
    return load_ocr_settings(_load_mirror_raw_config(path))


def build_execution_plan(
    *,
    game_abbr: str,
    case: MirrorCase,
    verify_config_path: Path,
    case_run_id: str = "",
    batch_id: str = "",
) -> Dict[str, Any]:
    cfg = _load_verify_config(verify_config_path)
    game = load_game_profile(game_abbr)
    devices = _device_map(cfg)
    jobs = []
    for actor in case.actors:
        dev = devices.get(actor.device)
        if not dev:
            raise ValueError(f"设备未配置: {actor.device}")
        jobs.append(
            {
                "device_id": dev.device_id,
                "label": dev.label or dev.device_id,
                "actor": {
                    "device": actor.device,
                    "account": actor.account,
                    "room": actor.room_id,
                    "enter_at_sec": actor.enter_at_sec,
                },
            }
        )
    return {
        "case_id": case.case_id,
        "case_ids": [case.case_id],
        "case_run_id": case_run_id,
        "batch_id": batch_id,
        "title": case.title,
        "game_abbr": game_abbr,
        "game_name": game.display_name,
        "ini_template": case.ini_template,
        "ini_override": case.ini_override,
        "expect": asdict(case.expect),
        "jobs": jobs,
    }


def run_case(
    *,
    game_abbr: str,
    case_id: str,
    verify_config_path: Path,
    execute: bool = False,
    connect_adb: bool = True,
    cases_dir: Optional[Path] = None,
    store: Optional[ExecutionStore] = None,
    batch_id: str = "",
    case_run: Optional[CaseRunRecord] = None,
) -> Dict[str, Any]:
    """执行单个逻辑用例 case_id → 1 个 case_run → N 个 rpa_exec_id（每设备一条）。"""
    case = load_case(game_abbr, case_id, cases_dir)

    if execute and store is None:
        store = ExecutionStore.for_game(game_abbr, batch_id=batch_id or None, base=_REPORTS_ROOT)

    if execute and case_run is None and store is not None:
        case_run = store.begin_case_run([case.case_id], title=case.title, relationship="1:N")

    case_run_id = case_run.case_run_id if case_run else ""

    plan = build_execution_plan(
        game_abbr=game_abbr,
        case=case,
        verify_config_path=verify_config_path,
        case_run_id=case_run_id,
        batch_id=store.batch_id if store else batch_id,
    )

    area_catalog_dict: Dict[str, Any] = {}
    try:
        area_catalog = _load_area_catalog_for_game(game_abbr, verify_config_path)
        area_catalog_dict = area_catalog.to_dict()
        plan["areainfo"] = {
            "appcode": area_catalog.appcode,
            "halls": area_catalog.halls,
            "room_count": len(area_catalog.rooms),
        }
        plan["nav_preview"] = preview_nav_for_case(area_catalog, case, game=load_game_profile(game_abbr))
    except Exception as exc:
        logger.warning("[areainfo] 拉取失败: %s", exc)
        plan["areainfo"] = {"error": str(exc)}

    cfg_mgr = ConfigManager(game_abbr)
    ini_preview = cfg_mgr.apply(
        ini_template=case.ini_template,
        ini_override=_normalize_ini_override(case.ini_override),
        dry_run=True,
    )
    plan["ini_preview_head"] = "\n".join(ini_preview.splitlines()[:20])

    if not execute:
        return {"ok": True, "dry_run": True, "plan": plan}

    cfg = _load_verify_config(verify_config_path)
    game = load_game_profile(game_abbr)
    judgment_settings = load_judgment_settings(_load_mirror_raw_config(verify_config_path))

    if connect_adb:
        from startup_verify.server.orchestrator import connect_adb_devices

        plan["adb"] = connect_adb_devices([d.device_id for d in cfg.devices])

    cfg_mgr.apply(
        ini_template=case.ini_template,
        ini_override=_normalize_ini_override(case.ini_override),
        dry_run=False,
    )

    device_reports: Dict[str, Dict[str, Any]] = {}
    rpa_exec_by_label: Dict[str, str] = {}
    rpa_params = {
        "app_launch_wait_sec": cfg.rpa.app_launch_wait_sec,
        "app_launch_retries": cfg.rpa.app_launch_retries,
        "step_wait_sec": cfg.rpa.step_wait_sec,
        "search_result_wait_sec": cfg.rpa.search_result_wait_sec,
        "room_check_timeout_sec": case.expect.max_wait_sec,
        "room_check_poll_sec": 5.0,
    }
    ocr_settings = _ocr_settings_from_verify(verify_config_path)
    plan["ocr"] = {"api_url": ocr_settings.api_url, "serve_host": ocr_settings.serve_host}
    plan["judgment"] = {"mode": judgment_settings.get("mode")}

    assert case_run is not None and store is not None

    from startup_verify.rpa.appium_bootstrap import ensure_desktop_sdk_on_path
    from startup_verify.rpa.concurrency import _prepare_appium_for_execute, _shared_appium_port

    ensure_desktop_sdk_on_path()
    _prepare_appium_for_execute(cfg)

    def _resolve_appium_port(device) -> int:
        if cfg.rpa.dual_appium_server:
            return device.appium_port
        return _shared_appium_port(cfg)

    bootstrap_gap = float(getattr(cfg.rpa, "session_bootstrap_interval_sec", 0.0) or 0.0)
    device_jobs: List[MirrorDeviceJob] = []
    actors_by_device = {a.device: a for a in case.actors}
    for idx, (device, actor) in enumerate(actors_by_device.items()):
        dev = _device_map(cfg)[actor.device]
        rpa_rec = store.register_rpa_exec(
            case_run,
            device=dev.label,
            device_id=dev.device_id,
            account=actor.account,
            room_id=actor.room_id,
            seq=idx,
        )
        artifact_dir = (
            _REPO_ROOT
            / "tests"
            / "mirror_robot_artifacts"
            / game_abbr
            / case.case_id
            / case_run.case_run_id
            / rpa_rec.rpa_exec_id
        )
        device_jobs.append(
            MirrorDeviceJob(
                game_abbr=game_abbr,
                actor=asdict(actor),
                app_package=cfg.app.package,
                app_activity=cfg.app.activity,
                verify_config_path=str(verify_config_path),
                rpa_params=rpa_params,
                device_id=dev.device_id,
                device_label=dev.label,
                system_port=dev.system_port,
                appium_port=_resolve_appium_port(dev),
                appium_host=cfg.rpa.appium_host,
                appium_auto_start_server=cfg.rpa.appium_auto_start_server,
                rpa_exec_id=rpa_rec.rpa_exec_id,
                case_run_id=case_run.case_run_id,
                case_ids=list(case_run.case_ids),
                artifact_dir=str(artifact_dir),
                startup_delay_sec=idx * bootstrap_gap,
                ocr_api_url=ocr_settings.api_url,
                ocr_serve_host=ocr_settings.serve_host,
                ocr_timeout_sec=ocr_settings.timeout_sec,
                ocr_retries=ocr_settings.retries,
                area_catalog=area_catalog_dict,
            )
        )

    worker_count = min(len(device_jobs), max(1, cfg.rpa.max_workers))
    if worker_count <= 1:
        for job in device_jobs:
            report = run_mirror_device_job(job)
            store.finish_rpa_exec(job.rpa_exec_id, report, ok=bool(report.get("ok")))
            device_reports[report["label"]] = report
            rpa_exec_by_label[report["label"]] = report.get("rpa_exec_id", "")
    else:
        logger.info("[RPA] 多设备并行 execute，ProcessPool worker=%s", worker_count)
        with ProcessPoolExecutor(max_workers=worker_count) as pool:
            future_map = {pool.submit(run_mirror_device_job, job): job for job in device_jobs}
            for future in as_completed(future_map):
                job = future_map[future]
                try:
                    report = future.result()
                except Exception as exc:
                    logger.exception("[RPA] 设备 %s 子进程失败", job.device_id)
                    report = {
                        "rpa_exec_id": job.rpa_exec_id,
                        "case_run_id": job.case_run_id,
                        "case_ids": list(job.case_ids),
                        "device_id": job.device_id,
                        "label": job.device_label,
                        "room_id": job.actor.get("room_id", 0),
                        "ok": False,
                        "error": str(exc),
                        "steps": [],
                        "polls": [],
                    }
                store.finish_rpa_exec(job.rpa_exec_id, report, ok=bool(report.get("ok")))
                device_reports[report["label"]] = report
                rpa_exec_by_label[report["label"]] = report.get("rpa_exec_id", "")

    judgment: JudgmentRecord = judge_case_run(
        case=case,
        case_run_id=case_run.case_run_id,
        case_ids=list(case_run.case_ids),
        device_reports=device_reports,
        rpa_exec_map=rpa_exec_by_label,
        settings=judgment_settings,
    )
    store.attach_judgment(case_run.case_run_id, judgment.judgment_id)
    store.finish_case_run(case_run.case_run_id, ok=judgment.ok)

    manifest_path = store.save()
    _write_judgment(store.root, judgment)

    result = {
        "ok": judgment.ok,
        "dry_run": False,
        "batch_id": store.batch_id,
        "case_id": case.case_id,
        "case_run_id": case_run.case_run_id,
        "rpa_exec_ids": list(case_run.rpa_exec_ids),
        "judgment_id": judgment.judgment_id,
        "plan": plan,
        "device_reports": device_reports,
        "judgment": judgment.to_dict(),
        "execution_manifest": str(manifest_path),
        "relationship": {
            "case_to_run": "1:1",
            "run_to_rpa": f"1:{len(case_run.rpa_exec_ids)}",
        },
    }
    _write_report(store.root, case.case_id, case_run.case_run_id, result)

    try:
        cfg_mgr.restore()
    except Exception as exc:
        logger.warning("恢复 MirrorRobotConfig 失败: %s", exc)

    return result


def run_cases_shared(
    *,
    game_abbr: str,
    case_ids: List[str],
    verify_config_path: Path,
    execute: bool = False,
    cases_dir: Optional[Path] = None,
    batch_id: str = "",
) -> Dict[str, Any]:
    """多对 1：多个逻辑用例 ID 共享一次 case_run / 同一批 RPA（同一镜像局做多条断言）。"""
    cases = [load_case(game_abbr, cid, cases_dir) for cid in case_ids]
    if not execute:
        return {
            "ok": True,
            "dry_run": True,
            "relationship": "N:1",
            "case_ids": case_ids,
            "plans": [
                build_execution_plan(game_abbr=game_abbr, case=c, verify_config_path=verify_config_path)
                for c in cases
            ],
        }

    primary = cases[0]
    store = ExecutionStore.for_game(game_abbr, batch_id=batch_id or None, base=_REPORTS_ROOT)
    case_run = store.begin_case_run(
        case_ids,
        title=" | ".join(c.title for c in cases),
        relationship="N:1",
    )

    single = run_case(
        game_abbr=game_abbr,
        case_id=primary.case_id,
        verify_config_path=verify_config_path,
        execute=True,
        connect_adb=True,
        cases_dir=cases_dir,
        store=store,
        case_run=case_run,
    )

    extra_judgments = []
    all_ok = single.get("ok", False)
    for case in cases[1:]:
        j = judge_case_run(
            case=case,
            case_run_id=case_run.case_run_id,
            case_ids=case_ids,
            device_reports=single.get("device_reports") or {},
            settings=load_judgment_settings(_load_mirror_raw_config(verify_config_path)),
        )
        store.attach_judgment(case_run.case_run_id, j.judgment_id)
        _write_judgment(store.root, j, suffix=case.case_id)
        extra_judgments.append(j.to_dict())
        all_ok = all_ok and j.ok

    store.finish_case_run(case_run.case_run_id, ok=all_ok)
    manifest_path = store.save()
    return {
        **single,
        "ok": all_ok,
        "case_ids": case_ids,
        "relationship": {"cases_to_run": "N:1", "run_to_rpa": f"1:{len(case_run.rpa_exec_ids)}"},
        "extra_judgments": extra_judgments,
        "execution_manifest": str(manifest_path),
    }


def run_suite(
    *,
    game_abbr: str,
    module: str = "",
    verify_config_path: Path,
    execute: bool = False,
    cases_dir: Optional[Path] = None,
) -> Dict[str, Any]:
    """1 批次 : N 用例，每用例独立 case_run（1:1 : N rpa）。"""
    cases = load_suite(game_abbr, module=module, cases_dir=cases_dir)
    store = ExecutionStore.for_game(game_abbr, base=_REPORTS_ROOT) if execute else None
    results = []
    ok = True
    for case in cases:
        if case.automation == "na":
            continue
        item = run_case(
            game_abbr=game_abbr,
            case_id=case.case_id,
            verify_config_path=verify_config_path,
            execute=execute,
            cases_dir=cases_dir,
            store=store,
            batch_id=store.batch_id if store else "",
        )
        results.append(
            {
                "case_id": case.case_id,
                "case_run_id": item.get("case_run_id"),
                "rpa_exec_ids": item.get("rpa_exec_ids"),
                "ok": item.get("ok"),
            }
        )
        ok = ok and bool(item.get("ok"))

    manifest = str(store.save()) if store else ""
    return {
        "ok": ok,
        "batch_id": store.batch_id if store else "",
        "count": len(results),
        "results": results,
        "execution_manifest": manifest,
        "relationship": "1 batch : N case_runs; each case_run : N rpa_execs",
    }


def _normalize_ini_override(raw: Dict[str, Any]) -> Dict[str, Dict[str, str]]:
    out: Dict[str, Dict[str, str]] = {}
    for section, kv in (raw or {}).items():
        if isinstance(kv, dict):
            out[str(section)] = {str(k): str(v) for k, v in kv.items()}
    return out


def _write_report(run_root: Path, case_id: str, case_run_id: str, payload: Dict[str, Any]) -> Path:
    path = run_root / f"report_{case_id}_{case_run_id}.json"
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def _write_judgment(run_root: Path, judgment: JudgmentRecord, suffix: str = "") -> Path:
    name = f"judgment_{judgment.judgment_id}"
    if suffix:
        name += f"_{suffix}"
    path = run_root / f"{name}.json"
    path.write_text(json.dumps(judgment.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8")
    return path
