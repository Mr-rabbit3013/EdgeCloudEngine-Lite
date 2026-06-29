# -*- coding: utf-8 -*-
from __future__ import annotations

import json
import logging
import tempfile
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any, Dict, List

from startup_verify.benchmark.config import BenchmarkConfig
from startup_verify.benchmark.desktop_baseline import HostResourceSamplerNetOfDesktop
from startup_verify.benchmark.experiments.adb_utils import (
    adb_devices,
    make_temp_verify_config,
    resolve_benchmark_devices,
)
from startup_verify.benchmark.metrics import (
    Timer,
    latency_summary_ms,
    measure_host_resources,
    merge_resource_payload,
    run_call_with_timeout,
)
from startup_verify.runner import run_logic_only
from startup_verify.rpa.ocr_helper import capture_device_png, ocr_image
from startup_verify.verify_config import VerifyConfig, load_verify_config, require_devices

logger = logging.getLogger(__name__)


def _make_benchmark_verify_config_path(
    cfg: BenchmarkConfig,
    *,
    device_limit: int,
    short_timeouts: bool,
) -> Path:
    raw = json.loads(cfg.verify_config_path.read_text(encoding="utf-8"))
    if device_limit > 0:
        raw["devices"] = (raw.get("devices") or [])[:device_limit]
    if short_timeouts:
        rpa = dict(raw.get("rpa") or {})
        rpa["mode_screen_timeout_sec"] = min(float(rpa.get("mode_screen_timeout_sec", 120)), 45)
        rpa["mode_sync_timeout_sec"] = min(float(rpa.get("mode_sync_timeout_sec", 180)), 90)
        rpa["app_launch_wait_sec"] = min(float(rpa.get("app_launch_wait_sec", 15)), 10)
        rpa["search_result_wait_sec"] = min(float(rpa.get("search_result_wait_sec", 4)), 4)
        raw["rpa"] = rpa
    tmp = Path(tempfile.mkstemp(suffix="_benchmark_verify.json")[1])
    tmp.write_text(json.dumps(raw, ensure_ascii=False, indent=2), encoding="utf-8")
    return tmp


def _run_appium_warmup_benchmark(verify_cfg: VerifyConfig, *, timeout_sec: int) -> Dict[str, Any]:
    from startup_verify.rpa.appium_bootstrap import ensure_desktop_sdk_on_path, warmup_appium_session

    timer = Timer()
    device_results: List[Dict[str, Any]] = []
    ensure_desktop_sdk_on_path()
    single_server = not verify_cfg.rpa.dual_appium_server
    shared_port = verify_cfg.devices[0].appium_port if verify_cfg.devices else 4723

    with measure_host_resources() as host:
        sampler = HostResourceSamplerNetOfDesktop(interval_sec=0.25)
        sampler.start()
        for device in verify_cfg.devices:
            dev_timer = Timer()
            appium_port = device.appium_port if verify_cfg.rpa.dual_appium_server else shared_port

            def _warmup_one(dev=device, port=appium_port) -> None:
                warmup_appium_session(
                    host=verify_cfg.rpa.appium_host,
                    port=port,
                    device_id=dev.device_id,
                    system_port=dev.system_port,
                    app_package=verify_cfg.app.package,
                    app_activity=verify_cfg.app.activity,
                    auto_start_server=verify_cfg.rpa.appium_auto_start_server,
                )

            _, err = run_call_with_timeout(_warmup_one, float(timeout_sec))
            ok = err is None
            entry: Dict[str, Any] = {
                "device_id": device.device_id,
                "label": device.label,
                "appium_port": appium_port,
                "system_port": device.system_port,
                "ok": ok,
                "elapsed_ms": round(dev_timer.elapsed_ms(), 2),
            }
            if err:
                entry["error"] = err
                logger.warning("[E1-3] Appium warmup skipped device=%s: %s", device.device_id, err)
            else:
                logger.info("[E1-3] Appium warmup ok device=%s port=%s", device.device_id, appium_port)
            device_results.append(entry)
        during = sampler.stop()

    success = sum(1 for item in device_results if item.get("ok"))
    total = len(device_results)
    result: Dict[str, Any] = {
        "id": "E1-3",
        "name": "appium_serial_warmup",
        "ok": success == total and total > 0,
        "partial_ok": success > 0 and success < total,
        "success_count": success,
        "device_count": total,
        "devices": device_results,
        "elapsed_ms": round(timer.elapsed_ms(), 2),
        "timeout_sec": timeout_sec,
        "dual_appium_server": verify_cfg.rpa.dual_appium_server,
        "shared_appium_port": shared_port if single_server else None,
        "note": "single shared Appium server" if single_server else "per-device Appium server ports",
        **merge_resource_payload(host, during=during),
    }
    if success == 0 and total > 0:
        result["skipped"] = True
        result["reason"] = "all devices failed Appium warmup"
    return result


def _run_execute_plan_benchmark(cfg: BenchmarkConfig, *, matched_devices: List[str]) -> Dict[str, Any]:
    from startup_verify.benchmark.experiments.rpa_lite import FLOW_NOTE_ZH, run_benchmark_lite_rpa

    timeout_sec = max(30, cfg.experiments.e1_execute_plan_timeout_sec)
    short_timeouts = cfg.experiments.e1_execute_plan_short_timeouts
    lite_rpa = cfg.experiments.e1_execute_plan_lite_rpa
    verify_path = make_temp_verify_config(
        cfg.verify_config_path,
        matched_devices,
        short_timeouts=short_timeouts,
    )
    timer = Timer()

    def _execute() -> Dict[str, Any]:
        if lite_rpa:
            return run_benchmark_lite_rpa(
                str(verify_path),
                device_limit=0,
                expected_devices=len(matched_devices),
            )
        from startup_verify.runner import run_execute_plan

        return run_execute_plan(verify_path, connect_adb=False)

    with measure_host_resources() as host:
        sampler = HostResourceSamplerNetOfDesktop(interval_sec=0.25)
        sampler.start()
        exec_result, err = run_call_with_timeout(_execute, float(timeout_sec))
        during = sampler.stop()
    elapsed_ms = round(timer.elapsed_ms(), 2)
    host_payload = merge_resource_payload(host, during=during)

    if err and exec_result is None:
        logger.warning("[E1-1] execute_plan skipped: %s", err)
        return {
            "id": "E1-1",
            "name": "startup_verify_execute_plan_lite" if lite_rpa else "startup_verify_execute_plan",
            "ok": False,
            "skipped": True,
            "reason": err,
            "elapsed_ms": elapsed_ms,
            "device_limit": len(matched_devices),
            "matched_devices": matched_devices,
            "timeout_sec": timeout_sec,
            "short_timeouts": short_timeouts,
            "lite_rpa": lite_rpa,
            "verify_config_used": str(verify_path),
            **host_payload,
        }

    reports = (exec_result or {}).get("reports") or []
    success = sum(1 for item in reports if item.get("ok"))
    total = len(reports)
    ok = bool((exec_result or {}).get("ok"))
    result: Dict[str, Any] = {
        "id": "E1-1",
        "name": "startup_verify_execute_plan_lite" if lite_rpa else "startup_verify_execute_plan",
        "ok": ok,
        "partial_ok": success > 0 and success < total,
        "success_count": success,
        "device_count": total,
        "elapsed_ms": elapsed_ms,
        "device_limit": len(matched_devices),
        "matched_devices": matched_devices,
        "timeout_sec": timeout_sec,
        "short_timeouts": short_timeouts,
        "lite_rpa": lite_rpa,
        "flow_note": (exec_result or {}).get("flow_note_zh") or (FLOW_NOTE_ZH if lite_rpa else ""),
        "verify_config_used": str(verify_path),
        "reports": reports,
        **host_payload,
    }
    if not ok:
        result["skipped"] = False
        result["reason"] = "one or more devices failed RPA flow; benchmark continued"
        failed = [item for item in reports if not item.get("ok")]
        if failed:
            result["failed_devices"] = [
                {
                    "device_id": item.get("device_id"),
                    "label": item.get("label"),
                    "error": item.get("error") or item.get("message") or "unknown",
                }
                for item in failed
            ]
    if err:
        result["warning"] = err
    logger.info("[E1-1] execute_plan finished ok=%s success=%d/%d elapsed_ms=%s", ok, success, total, elapsed_ms)
    return result


def _one_screencap(device_id: str) -> float:
    timer = Timer()
    png = capture_device_png(device_id)
    try:
        return timer.elapsed_ms()
    finally:
        try:
            png.unlink(missing_ok=True)
        except OSError:
            pass


def _one_screencap_ocr(device_id: str) -> Dict[str, Any]:
    timer = Timer()
    png_path: Path | None = None
    try:
        png_path = capture_device_png(device_id)
        cap_ms = timer.elapsed_ms()
        ocr_timer = Timer()
        results = ocr_image(png_path)
        ocr_ms = ocr_timer.elapsed_ms()
        return {
            "ok": True,
            "screencap_ms": round(cap_ms, 2),
            "ocr_ms": round(ocr_ms, 2),
            "total_ms": round(cap_ms + ocr_ms, 2),
            "ocr_line_count": len(results),
        }
    except Exception as exc:
        return {"ok": False, "error": str(exc), "total_ms": round(timer.elapsed_ms(), 2)}
    finally:
        if png_path is not None:
            try:
                png_path.unlink(missing_ok=True)
            except OSError:
                pass


def _run_concurrency_benchmark(
    *,
    device_ids: List[str],
    levels: List[int],
    rounds: int,
    worker_fn,
    label: str,
    sample_interval_sec: float = 0.25,
) -> Dict[str, Any]:
    if not device_ids:
        return {"skipped": True, "reason": "no_online_devices", "label": label}

    level_results: List[Dict[str, Any]] = []
    for level in levels:
        level = max(1, min(level, len(device_ids)))
        pool_devices = (device_ids * ((level // len(device_ids)) + 1))[:level]
        samples: List[float] = []
        errors = 0
        wall_timer = Timer()
        sampler = HostResourceSamplerNetOfDesktop(interval_sec=sample_interval_sec)
        with measure_host_resources() as host:
            sampler.start()
            with ThreadPoolExecutor(max_workers=level) as pool:
                for _ in range(rounds):
                    futures = [pool.submit(worker_fn, dev) for dev in pool_devices]
                    for fut in as_completed(futures):
                        result = fut.result()
                        if isinstance(result, dict):
                            if result.get("ok") is False:
                                errors += 1
                            samples.append(float(result.get("total_ms") or result.get("screencap_ms") or 0))
                        else:
                            samples.append(float(result))
            during = sampler.stop()
        resource_payload = merge_resource_payload(host, during=during)
        level_results.append(
            {
                "concurrency": level,
                "rounds": rounds,
                "devices_used": pool_devices,
                "wall_ms": round(wall_timer.elapsed_ms(), 2),
                "latency_ms": latency_summary_ms(samples),
                "errors": errors,
                **resource_payload,
            }
        )
        peak_cpu = (during or {}).get("cpu_percent_peak")
        mem_peak = (during or {}).get("memory_used_gb_peak")
        logger.info(
            "[E1] %s concurrency=%d p95=%s cpu_peak=%s mem_used_peak_gb=%s",
            label,
            level,
            level_results[-1]["latency_ms"].get("p95_ms"),
            peak_cpu,
            mem_peak,
        )
    return {"skipped": False, "label": label, "levels": level_results}


def run_e1_capacity(cfg: BenchmarkConfig) -> List[Dict[str, Any]]:
    results: List[Dict[str, Any]] = []
    verify_cfg = load_verify_config(str(cfg.verify_config_path))
    configured = [d.device_id for d in require_devices(verify_cfg)]
    matched = resolve_benchmark_devices(
        configured,
        use_adb_online_only=cfg.experiments.e1_use_adb_online_devices,
    )
    online = adb_devices()

    rounds = max(1, cfg.experiments.e1_screencap_rounds)
    scap_levels = cfg.experiments.e1_screencap_concurrency_levels or [1]
    ocr_levels = cfg.experiments.e1_ocr_concurrency_levels or [1]
    sample_interval = cfg.resource_limits.host_sample_interval_sec

    if not matched:
        results.append(
            {
                "id": "E1-0",
                "name": "device_availability",
                "skipped": True,
                "reason": "configured MuMu/emulator not online; start emulators and adb connect",
                "configured_devices": configured,
                "online_devices": online,
                "matched_devices": matched,
            }
        )
    else:
        with measure_host_resources() as serial_host:
            sampler = HostResourceSamplerNetOfDesktop(interval_sec=sample_interval)
            sampler.start()
            per_device: List[Dict[str, Any]] = []
            for device_id in matched:
                samples = []
                for _ in range(rounds):
                    try:
                        samples.append(_one_screencap(device_id))
                    except Exception as exc:
                        logger.warning("[E1-4] screencap failed device=%s: %s", device_id, exc)
                per_device.append({"device_id": device_id, "latency_ms": latency_summary_ms(samples)})
            during = sampler.stop()
        results.append(
            {
                "id": "E1-4",
                "name": "adb_screencap_serial",
                "rounds": rounds,
                "devices": per_device,
                **merge_resource_payload(serial_host, during=during),
            }
        )

        scap_result = _run_concurrency_benchmark(
            device_ids=matched,
            levels=scap_levels,
            rounds=max(1, rounds // 2),
            worker_fn=_one_screencap,
            label="screencap",
            sample_interval_sec=sample_interval,
        )
        results.append(
            {
                "id": "E1-4b",
                "name": "adb_screencap_concurrent",
                **scap_result,
            }
        )

        if cfg.experiments.e1_ocr_concurrency_enabled:
            ocr_result = _run_concurrency_benchmark(
                device_ids=matched,
                levels=ocr_levels,
                rounds=max(1, rounds // 3),
                worker_fn=_one_screencap_ocr,
                label="screencap_ocr",
                sample_interval_sec=sample_interval,
            )
            results.append(
                {
                    "id": "E1-2",
                    "name": "ocr_concurrency",
                    **ocr_result,
                }
            )
        else:
            results.append(
                {
                    "id": "E1-2",
                    "name": "ocr_concurrency",
                    "skipped": True,
                    "reason": "e1_ocr_concurrency_enabled=false in benchmark_config.json",
                    "label": "screencap_ocr",
                }
            )

    dry_repeat = max(1, cfg.experiments.e1_dry_run_repeat)
    dry_samples: List[float] = []
    for i in range(dry_repeat):
        timer = Timer()
        run_logic_only(cfg.verify_config_path)
        dry_samples.append(timer.elapsed_ms())
    results.append(
        {
            "id": "E1-dry",
            "name": "dry_run_repeat",
            "repeat": dry_repeat,
            "latency_ms": latency_summary_ms(dry_samples),
        }
    )

    if cfg.experiments.e1_appium_warmup and matched:
        try:
            scale_verify = load_verify_config(str(make_temp_verify_config(cfg.verify_config_path, matched)))
            results.append(
                _run_appium_warmup_benchmark(
                    scale_verify,
                    timeout_sec=cfg.experiments.e1_appium_warmup_timeout_sec,
                )
            )
        except Exception as exc:
            logger.warning("[E1-3] Appium warmup block skipped: %s", exc)
            results.append(
                {
                    "id": "E1-3",
                    "name": "appium_serial_warmup",
                    "ok": False,
                    "skipped": True,
                    "reason": str(exc),
                }
            )

    if cfg.experiments.e1_execute_plan and matched:
        try:
            results.append(_run_execute_plan_benchmark(cfg, matched_devices=matched))
        except Exception as exc:
            logger.warning("[E1-1] execute_plan block skipped: %s", exc)
            results.append(
                {
                    "id": "E1-1",
                    "name": "startup_verify_execute_plan",
                    "ok": False,
                    "skipped": True,
                    "reason": str(exc),
                }
            )

    return results
