# -*- coding: utf-8 -*-
"""从实验原始数据汇总 CPU/内存损耗，支撑容器数量与性能结论。"""
from __future__ import annotations

from typing import Any, Dict, List, Optional

from startup_verify.benchmark.config import BenchmarkConfig


def _level_resource_rows(
    exp: Dict[str, Any],
    *,
    workload: str,
    idle_during: Dict[str, Any],
) -> List[Dict[str, Any]]:
    from startup_verify.benchmark.isolation import net_resource_cost

    rows: List[Dict[str, Any]] = []
    for level in exp.get("levels") or []:
        if not isinstance(level, dict):
            continue
        cost = level.get("resource_cost") or {}
        during = level.get("host_during") or {}
        delta = level.get("host_delta") or {}
        rows.append(
            {
                "workload": workload,
                "concurrency": level.get("concurrency"),
                "latency_p95_ms": (level.get("latency_ms") or {}).get("p95_ms"),
                "wall_ms": level.get("wall_ms"),
                "memory_used_gb_delta": delta.get("memory_used_gb_delta"),
                "cpu_percent_peak": during.get("cpu_percent_peak"),
                "cpu_percent_avg": during.get("cpu_percent_avg"),
                "memory_used_gb_peak": during.get("memory_used_gb_peak"),
                "memory_used_gb_avg": during.get("memory_used_gb_avg"),
                "memory_available_gb_min": during.get("memory_available_gb_min"),
                "memory_percent_peak": during.get("memory_percent_peak"),
                "cursor_dingtalk": during.get("cursor_dingtalk"),
                "host_net_of_cursor_dingtalk": during.get("host_net_of_cursor_dingtalk"),
                "net_resource_cost": net_resource_cost(cost, idle_during) if cost else None,
                "errors": level.get("errors"),
            }
        )
    return rows


def _find_exp(experiments: List[Dict[str, Any]], exp_id: str) -> Optional[Dict[str, Any]]:
    for item in experiments:
        if item.get("id") == exp_id:
            return item
    return None


def _cpu_net_peak(row: Dict[str, Any]) -> Optional[float]:
    net = (row.get("net_resource_cost") or {}).get("cpu_net") or {}
    peak_net = net.get("peak_net")
    if isinstance(peak_net, (int, float)):
        return float(peak_net)
    peak = row.get("cpu_percent_peak")
    return float(peak) if isinstance(peak, (int, float)) else None


def _cpu_slope_per_device(matrix: List[Dict[str, Any]], workload: str) -> Optional[float]:
    rows = [
        r
        for r in matrix
        if r.get("workload") == workload and isinstance(r.get("concurrency"), int)
    ]
    if len(rows) < 2:
        return None
    rows.sort(key=lambda r: int(r["concurrency"]))
    low, high = rows[0], rows[-1]
    c_lo, c_hi = int(low["concurrency"]), int(high["concurrency"])
    if c_hi <= c_lo:
        return None
    net_lo = _cpu_net_peak(low)
    net_hi = _cpu_net_peak(high)
    if net_lo is None or net_hi is None:
        return None
    # c=1 已打满可持续 CPU 时，斜率无意义（饱和 workload）
    peak_lo = low.get("cpu_percent_peak")
    if isinstance(peak_lo, (int, float)) and float(peak_lo) >= 95.0:
        return None
    if abs(net_hi - net_lo) < 1.0:
        return None
    return max(0.5, (net_hi - net_lo) / (c_hi - c_lo))


def _build_cpu_analysis(
    concurrency_matrix: List[Dict[str, Any]],
    idle_during: Dict[str, Any],
    limits: Dict[str, Any],
) -> Dict[str, Any]:
    max_cpu = float(limits.get("max_cpu_percent_sustained", 85.0))
    idle_cpu = float(idle_during.get("cpu_percent_avg") or 0)
    cpu_headroom = max(0.0, max_cpu - idle_cpu)

    workload_rows: List[Dict[str, Any]] = []
    for row in concurrency_matrix:
        net = row.get("net_resource_cost") or {}
        cpu_net = (net.get("cpu_net") or {}) if net.get("available") else {}
        peak = row.get("cpu_percent_peak")
        avg = row.get("cpu_percent_avg")
        workload_rows.append(
            {
                "workload": row.get("workload"),
                "concurrency": row.get("concurrency"),
                "cpu_percent_peak": peak,
                "cpu_percent_avg": avg,
                "cpu_percent_peak_net": cpu_net.get("peak_net"),
                "cpu_percent_avg_net": cpu_net.get("avg_net"),
                "within_sustained_limit": isinstance(peak, (int, float)) and float(peak) < max_cpu,
            }
        )

    slopes: Dict[str, Optional[float]] = {}
    max_concurrency_by_cpu: Dict[str, Optional[int]] = {}
    max_cpu = float(limits.get("max_cpu_percent_sustained", 85.0))
    for workload in ("screencap", "screencap_ocr"):
        slope = _cpu_slope_per_device(concurrency_matrix, workload)
        slopes[workload] = round(slope, 2) if slope is not None else None
        rows_w = [r for r in concurrency_matrix if r.get("workload") == workload]
        c1_peak = next(
            (r.get("cpu_percent_peak") for r in rows_w if r.get("concurrency") == 1),
            None,
        )
        if isinstance(c1_peak, (int, float)) and float(c1_peak) >= max_cpu:
            max_concurrency_by_cpu[workload] = 1
        elif slope is None or slope <= 0:
            max_concurrency_by_cpu[workload] = None
        else:
            est = int(cpu_headroom / slope)
            max_concurrency_by_cpu[workload] = max(1, est)

    return {
        "idle_cpu_percent_avg": round(idle_cpu, 2),
        "idle_cpu_percent_peak": idle_during.get("cpu_percent_peak"),
        "max_cpu_percent_sustained_target": max_cpu,
        "cpu_headroom_vs_idle_avg": round(cpu_headroom, 2),
        "per_workload": workload_rows,
        "cpu_net_increment_per_device": slopes,
        "estimated_max_concurrency_by_cpu": max_concurrency_by_cpu,
    }


def _estimate_per_mumu_memory_gb(
    host_baseline: Dict[str, Any],
    matched_devices: int,
    os_reserve_gb: float,
) -> Optional[float]:
    if matched_devices <= 0:
        return None
    used = host_baseline.get("memory_used_gb")
    if not isinstance(used, (int, float)):
        return None
    return round(max(0.8, (float(used) - os_reserve_gb) / matched_devices), 2)


def _profile_stable_devices(
    *,
    memory_total_gb: float,
    cpu_logical: int,
    per_mumu_gb: float,
    os_reserve_gb: float,
    min_avail_gb: float,
    max_mem_pct: float,
    max_cpu: float,
    idle_cpu: float,
    screencap_cpu_slope: Optional[float],
    ocr_cpu_slope: Optional[float],
    verified_mumu: Optional[int] = None,
) -> Dict[str, Any]:
    mem_budget = memory_total_gb * (max_mem_pct / 100.0) - os_reserve_gb
    max_mumu_by_memory = max(0, int(mem_budget / per_mumu_gb)) if per_mumu_gb > 0 else 0
    headroom = max(0.0, max_cpu - idle_cpu)
    max_screencap_c = (
        max(1, int(headroom / screencap_cpu_slope))
        if screencap_cpu_slope and screencap_cpu_slope > 0
        else None
    )
    max_ocr_c = (
        1
        if ocr_cpu_slope is None
        else max(1, int(headroom / ocr_cpu_slope))
        if ocr_cpu_slope and ocr_cpu_slope > 0
        else 1
    )
    practical_mumu_cap = 8 if memory_total_gb >= 32 else 6 if memory_total_gb >= 24 else 4
    stable_mumu = min(max_mumu_by_memory, practical_mumu_cap)
    binding: List[str] = []
    if verified_mumu is not None:
        stable_mumu = min(verified_mumu, practical_mumu_cap)
        if verified_mumu >= max_mumu_by_memory:
            binding.append("memory_at_limit_verified")
    if max_mumu_by_memory <= practical_mumu_cap:
        binding.append("memory")
    else:
        binding.append("practical_cap")
    if max_ocr_c == 1:
        binding.append("ocr_cpu_saturated")

    return {
        "max_mumu_by_memory": max_mumu_by_memory,
        "stable_mumu_instances": stable_mumu,
        "stable_screencap_concurrency": min(stable_mumu, max_screencap_c or stable_mumu),
        "stable_ocr_concurrency": min(max_ocr_c or 1, stable_mumu),
        "stable_rpa_lite_parallel": min(stable_mumu, 4 if memory_total_gb < 24 else 6),
        "recommended_worker_replicas": 1 if stable_mumu <= 4 else 2 if stable_mumu <= 8 else 4,
        "binding_factors": binding,
    }


def _build_configuration_profiles(
    *,
    host_baseline: Dict[str, Any],
    matched_devices: int,
    per_mumu_gb: float,
    os_reserve_gb: float,
    limits: Dict[str, Any],
    cpu_analysis: Dict[str, Any],
) -> List[Dict[str, Any]]:
    total = float(host_baseline.get("memory_total_gb") or 16)
    logical = int(host_baseline.get("cpu_count_logical") or 8)
    physical = int(host_baseline.get("cpu_count_physical") or logical // 2)
    idle_cpu = float(cpu_analysis.get("idle_cpu_percent_avg") or 0)
    max_cpu = float(limits.get("max_cpu_percent_sustained", 85.0))
    min_avail = float(limits.get("min_memory_available_gb", 2.0))
    max_mem_pct = float(limits.get("max_memory_percent", 90.0))
    sc_slope = (cpu_analysis.get("cpu_net_increment_per_device") or {}).get("screencap")
    ocr_slope = (cpu_analysis.get("cpu_net_increment_per_device") or {}).get("screencap_ocr")

    templates = [
        {
            "profile_id": "measured_host",
            "label_zh": "本机实测（当前实验机）",
            "memory_total_gb": total,
            "cpu_logical": logical,
            "cpu_physical": physical,
            "machine_count": 1,
            "verified": True,
        },
        {
            "profile_id": "single_32gb",
            "label_zh": "单机扩容 32GB / 16 逻辑核",
            "memory_total_gb": 32.0,
            "cpu_logical": 16,
            "cpu_physical": 8,
            "machine_count": 1,
            "verified": False,
        },
        {
            "profile_id": "single_64gb",
            "label_zh": "单机扩容 64GB / 32 逻辑核",
            "memory_total_gb": 64.0,
            "cpu_logical": 32,
            "cpu_physical": 16,
            "machine_count": 1,
            "verified": False,
        },
        {
            "profile_id": "dual_32gb_c2",
            "label_zh": "C2 双机各 32GB（横向扩展）",
            "memory_total_gb": 32.0,
            "cpu_logical": 16,
            "cpu_physical": 8,
            "machine_count": 2,
            "verified": False,
        },
    ]

    profiles: List[Dict[str, Any]] = []
    for tpl in templates:
        per_machine = _profile_stable_devices(
            memory_total_gb=float(tpl["memory_total_gb"]),
            cpu_logical=int(tpl["cpu_logical"]),
            per_mumu_gb=per_mumu_gb,
            os_reserve_gb=os_reserve_gb,
            min_avail_gb=min_avail,
            max_mem_pct=max_mem_pct,
            max_cpu=max_cpu,
            idle_cpu=idle_cpu,
            screencap_cpu_slope=sc_slope,
            ocr_cpu_slope=ocr_slope,
            verified_mumu=matched_devices if tpl.get("verified") else None,
        )
        machines = int(tpl.get("machine_count") or 1)
        profiles.append(
            {
                **tpl,
                **per_machine,
                "total_stable_mumu_fleet": per_machine["stable_mumu_instances"] * machines,
                "total_stable_ocr_concurrency_fleet": per_machine["stable_ocr_concurrency"] * machines,
                "extrapolation_note_zh": (
                    "实测数据"
                    if tpl.get("verified")
                    else f"按 MuMu 单实例约 {per_mumu_gb} GB、OCR CPU 斜率 {ocr_slope or '?'}%/台 外推"
                ),
            }
        )
    return profiles


def _derive_pre_experiment_baseline(
    *,
    idle_during: Dict[str, Any],
    host_baseline: Dict[str, Any],
    matched_devices: int,
    os_reserve_gb: float,
    limits: Dict[str, Any],
) -> Dict[str, Any]:
    """实验前期（负载压测前）宿主机已占用资源：空闲采样 + 配置中的 OS 预留拆分。"""
    idle_mem_avg = float(idle_during.get("memory_used_gb_avg") or 0)
    idle_mem_peak = float(idle_during.get("memory_used_gb_peak") or idle_mem_avg)
    idle_cpu_avg = float(idle_during.get("cpu_percent_avg") or 0)
    idle_cpu_peak = float(idle_during.get("cpu_percent_peak") or 0)
    total_gb = float(host_baseline.get("memory_total_gb") or 0)

    per_mumu_idle = None
    if matched_devices > 0 and idle_mem_avg > os_reserve_gb:
        per_mumu_idle = round((idle_mem_avg - os_reserve_gb) / matched_devices, 2)

    appium_gb = float(limits.get("appium_server_memory_gb", 0.35))
    worker_gb = float(limits.get("docker_worker_memory_gb_per_replica", 0.2))

    return {
        "method_zh": (
            "实验前基线 = 正式压测前 20s 空闲采样（已含当时在线的 MuMu）；"
            "容量对比统一用 **峰值**：负载峰值 − 空闲峰值"
        ),
        "measured_with_mumu_count": matched_devices,
        "idle_cpu_percent_avg": round(idle_cpu_avg, 2),
        "idle_cpu_percent_peak": round(idle_cpu_peak, 2) if idle_cpu_peak else None,
        "idle_memory_used_gb_avg": round(idle_mem_avg, 2),
        "idle_memory_used_gb_peak": round(idle_mem_peak, 2),
        "idle_memory_percent_peak": idle_during.get("memory_percent_peak"),
        "os_and_services_memory_gb": os_reserve_gb,
        "per_mumu_idle_memory_gb": per_mumu_idle,
        "appium_server_memory_gb": appium_gb,
        "docker_worker_memory_gb_per_replica": worker_gb,
        "host_memory_total_gb_at_measure": total_gb,
    }


def _worker_replicas_for_devices(device_count: int) -> int:
    if device_count <= 4:
        return 1
    if device_count <= 8:
        return 2
    return min(4, max(1, (device_count + 3) // 4))


def _piecewise_linear(points: List[tuple[int, float]], x: int) -> Optional[float]:
    if not points:
        return None
    pts = sorted((int(c), float(v)) for c, v in points)
    if len(pts) == 1:
        return pts[0][1]
    xs = [p[0] for p in pts]
    if x <= xs[0]:
        x0, y0 = pts[0]
        x1, y1 = pts[1]
    elif x >= xs[-1]:
        x0, y0 = pts[-2]
        x1, y1 = pts[-1]
    else:
        for i in range(len(pts) - 1):
            if pts[i][0] <= x <= pts[i + 1][0]:
                x0, y0 = pts[i]
                x1, y1 = pts[i + 1]
                break
        else:
            return pts[-1][1]
    if x1 == x0:
        return y0
    t = (x - x0) / (x1 - x0)
    return y0 + t * (y1 - y0)


def _workload_curve(matrix: List[Dict[str, Any]], workload: str) -> Dict[str, List[tuple[int, float]]]:
    curves: Dict[str, List[tuple[int, float]]] = {
        "cpu_percent_peak": [],
        "memory_used_gb_peak": [],
        "latency_p95_ms": [],
        "cpu_percent_avg": [],
    }
    for row in matrix:
        if row.get("workload") != workload:
            continue
        c = row.get("concurrency")
        if not isinstance(c, int):
            continue
        for key in curves:
            val = row.get(key) if key != "latency_p95_ms" else row.get("latency_p95_ms")
            if isinstance(val, (int, float)):
                curves[key].append((c, float(val)))
    return curves


def _mem_idle_plan_at_n(
    n: int,
    *,
    pre_baseline: Dict[str, Any],
    per_mumu_gb: float,
    limits: Dict[str, Any],
    profile: str = "production",
) -> Dict[str, Any]:
    """由实测拆分的单台 MuMu 待机内存 + 配置项，推算 N 台待机所需内存（非拍脑袋）。

    profile:
      - production: 生产规划（含 Worker、2GB 余量、90% 上限）
      - poc_lite: POC（无 Worker、1GB 余量、95% 上限，仍含 Appium）
      - poc_adb_only: 仅 ADB 截屏验证（无 Appium/Worker）
    """
    os_gb = float(pre_baseline.get("os_and_services_memory_gb") or 6.0)
    per_mumu = float(per_mumu_gb or pre_baseline.get("per_mumu_idle_memory_gb") or 1.6)
    appium_gb = float(pre_baseline.get("appium_server_memory_gb") or 0.35)
    worker_gb = float(pre_baseline.get("docker_worker_memory_gb_per_replica") or 0.2)

    if profile == "poc_lite":
        min_avail = 1.0
        max_mem_pct = 0.95
        include_appium = True
        include_worker = False
    elif profile == "poc_adb_only":
        min_avail = 1.0
        max_mem_pct = 0.95
        include_appium = False
        include_worker = False
    else:
        min_avail = float(limits.get("min_memory_available_gb", 2.0))
        max_mem_pct = float(limits.get("max_memory_percent", 90.0)) / 100.0
        include_appium = True
        include_worker = True

    replicas = _worker_replicas_for_devices(n) if include_worker else 0
    mumu_gb = round(n * per_mumu, 2)
    appium_part = appium_gb if include_appium else 0.0
    worker_part = round(worker_gb * replicas, 2) if include_worker else 0.0
    infra_gb = round(appium_part + worker_part, 2)
    mem_idle_gb = round(os_gb + mumu_gb + infra_gb, 2)
    recommended = round((mem_idle_gb + min_avail) / max_mem_pct, 1)
    return {
        "device_count": n,
        "memory_idle_gb": mem_idle_gb,
        "recommended_host_memory_gb_idle": recommended,
        "memory_profile": profile,
        "memory_breakdown_gb": {
            "os_and_services": os_gb,
            "mumu_idle": mumu_gb,
            "appium": appium_part,
            "docker_worker": worker_part,
            "min_avail_reserve": min_avail,
            "max_memory_percent": round(max_mem_pct * 100, 0),
        },
        "worker_replicas": replicas,
        "per_mumu_gb_source": per_mumu,
        "data_source": "formula_from_measured_per_mumu",
        "formula_zh": f"({mem_idle_gb} + {min_avail}) / {max_mem_pct*100:.0f}% = {recommended} GB",
    }


def _max_measured_load_increment_gb(
    *,
    matrix: List[Dict[str, Any]],
    experiments: List[Dict[str, Any]],
    idle_mem_avg_gb: float,
    mem_idle_at_matched: float,
    concurrency_cap: int,
    include_ocr: bool,
    matched_devices: int,
) -> Optional[float]:
    """负载期内存增量 = 实测峰值 − 实验前空闲基线（仅 c≤cap 的 E1 窗口）。"""
    increments: List[float] = []
    for row in matrix:
        if row.get("workload") == "screencap_ocr" and not include_ocr:
            continue
        c = row.get("concurrency")
        if not isinstance(c, int) or c > concurrency_cap:
            continue
        peak = row.get("memory_used_gb_peak")
        if isinstance(peak, (int, float)):
            increments.append(max(0.0, float(peak) - float(idle_mem_avg_gb)))
    lite = _find_exp(experiments, "E1-1")
    if lite and not lite.get("skipped") and concurrency_cap >= int(lite.get("device_count") or 0):
        during = lite.get("host_during") or {}
        peak = during.get("memory_used_gb_peak")
        if isinstance(peak, (int, float)) and matched_devices > 0:
            increments.append(max(0.0, float(peak) - float(mem_idle_at_matched)))
    return round(max(increments), 3) if increments else None


def _build_device_memory_plan_1_to_10(
    *,
    matrix: List[Dict[str, Any]],
    experiments: List[Dict[str, Any]],
    pre_baseline: Dict[str, Any],
    limits: Dict[str, Any],
    per_mumu_gb: float,
    matched_devices: int,
    include_ocr: bool,
) -> List[Dict[str, Any]]:
    idle_mem_avg = float(pre_baseline.get("idle_memory_used_gb_avg") or 0)
    min_avail = float(limits.get("min_memory_available_gb", 2.0))
    max_mem_pct = float(limits.get("max_memory_percent", 90.0)) / 100.0
    host_total = float(pre_baseline.get("host_memory_total_gb_at_measure") or 0)
    mem_idle_matched = _mem_idle_plan_at_n(
        matched_devices or 4,
        pre_baseline=pre_baseline,
        per_mumu_gb=per_mumu_gb,
        limits=limits,
    ).get("memory_idle_gb")

    rows: List[Dict[str, Any]] = []
    for n in range(1, 11):
        plan = _mem_idle_plan_at_n(n, pre_baseline=pre_baseline, per_mumu_gb=per_mumu_gb, limits=limits)
        row: Dict[str, Any] = dict(plan)
        row["verified_device_count_on_host"] = matched_devices > 0 and n == matched_devices

        load_inc: Optional[float] = None
        if matched_devices > 0 and n <= matched_devices:
            load_inc = _max_measured_load_increment_gb(
                matrix=matrix,
                experiments=experiments,
                idle_mem_avg_gb=idle_mem_avg,
                mem_idle_at_matched=float(mem_idle_matched or 0),
                concurrency_cap=n,
                include_ocr=include_ocr,
                matched_devices=matched_devices,
            )
            row["load_memory_increment_gb"] = load_inc
            row["load_increment_source"] = (
                f"E1 实测：{matched_devices} 台 MuMu 在线时并发≤{n} 的峰值内存 − 空闲基线 {idle_mem_avg} GB"
            )
            if load_inc is not None:
                under_load = round(float(plan["memory_idle_gb"]) + load_inc, 2)
                row["memory_under_load_gb"] = under_load
                row["recommended_host_memory_gb_under_load"] = round(
                    (under_load + min_avail) / max_mem_pct, 1
                )
        else:
            row["load_memory_increment_gb"] = None
            row["load_increment_source"] = (
                "未实测"
                if n > matched_devices
                else "无匹配实验数据"
            )

        rec = row.get("recommended_host_memory_gb_under_load") or row["recommended_host_memory_gb_idle"]
        if host_total > 0 and rec > host_total:
            row["feasibility_flags"] = ["memory_need_upgrade"]
        elif row.get("verified_device_count_on_host"):
            row["feasibility_flags"] = ["verified_idle_on_host"]
        else:
            row["feasibility_flags"] = []
        row["recommended_host_memory_gb"] = rec
        poc_lite = _mem_idle_plan_at_n(
            n, pre_baseline=pre_baseline, per_mumu_gb=per_mumu_gb, limits=limits, profile="poc_lite"
        )
        poc_adb = _mem_idle_plan_at_n(
            n, pre_baseline=pre_baseline, per_mumu_gb=per_mumu_gb, limits=limits, profile="poc_adb_only"
        )
        row["recommended_host_memory_gb_poc_lite"] = poc_lite["recommended_host_memory_gb_idle"]
        row["recommended_host_memory_gb_poc_adb_only"] = poc_adb["recommended_host_memory_gb_idle"]
        rows.append(row)
    return rows


def _build_memory_planning_guide(
    *,
    pre_baseline: Dict[str, Any],
    limits: Dict[str, Any],
    per_mumu_gb: float,
) -> Dict[str, Any]:
    """N=1 建议内存含义说明 + 可压缩方案（均基于同一套实测拆分，仅调整规划假设）。"""
    prod = _mem_idle_plan_at_n(1, pre_baseline=pre_baseline, per_mumu_gb=per_mumu_gb, limits=limits)
    poc_lite = _mem_idle_plan_at_n(
        1, pre_baseline=pre_baseline, per_mumu_gb=per_mumu_gb, limits=limits, profile="poc_lite"
    )
    poc_adb = _mem_idle_plan_at_n(
        1, pre_baseline=pre_baseline, per_mumu_gb=per_mumu_gb, limits=limits, profile="poc_adb_only"
    )
    b = prod.get("memory_breakdown_gb") or {}
    min_avail = float(limits.get("min_memory_available_gb", 2.0))
    max_pct = float(limits.get("max_memory_percent", 90.0))
    return {
        "meaning_zh": (
            "表中「建议主机 GB」= 宿主机 **总物理内存** 采购/规划值，"
            "不是单台 MuMu 占用。含 Windows 固定预留、配套组件、可用余量及利用率上限。"
        ),
        "n1_production_walkthrough": {
            "idle_components_gb": b,
            "idle_total_gb": prod.get("memory_idle_gb"),
            "min_avail_gb": min_avail,
            "max_memory_percent": max_pct,
            "formula_zh": prod.get("formula_zh"),
            "recommended_host_gb": prod.get("recommended_host_memory_gb_idle"),
        },
        "alternatives_gb": {
            "production": prod.get("recommended_host_memory_gb_idle"),
            "poc_lite": poc_lite.get("recommended_host_memory_gb_idle"),
            "poc_adb_only": poc_adb.get("recommended_host_memory_gb_idle"),
        },
        "reduction_strategies": [
            {
                "action_zh": "采用 POC 规划档（去掉 Docker Worker，余量 1GB、上限 95%）",
                "saves_approx_gb": round(
                    float(prod.get("recommended_host_memory_gb_idle") or 0)
                    - float(poc_lite.get("recommended_host_memory_gb_idle") or 0),
                    1,
                ),
                "result_n1_gb": poc_lite.get("recommended_host_memory_gb_idle"),
                "tradeoff_zh": "无容器 Worker；内存更紧，不适合长期生产",
            },
            {
                "action_zh": "仅 ADB 截屏验证（不启 Appium / Worker）",
                "saves_approx_gb": round(
                    float(prod.get("recommended_host_memory_gb_idle") or 0)
                    - float(poc_adb.get("recommended_host_memory_gb_idle") or 0),
                    1,
                ),
                "result_n1_gb": poc_adb.get("recommended_host_memory_gb_idle"),
                "tradeoff_zh": "无法跑 Appium RPA；只适合连通性与截屏压测",
            },
            {
                "action_zh": "在仅 1 台 MuMu 在线时重测 OS 空闲占用，下调 os_reserve_memory_gb",
                "saves_approx_gb": "待实测",
                "result_n1_gb": None,
                "tradeoff_zh": "当前 6 GB 来自 4 台在线时的配置预留，单机可能更低，需补实验",
            },
            {
                "action_zh": "降低 MuMu 分辨率 / 关闭无关安卓应用",
                "saves_approx_gb": "待实测",
                "result_n1_gb": None,
                "tradeoff_zh": "可能减少模拟器内存，幅度取决于游戏与分辨率",
            },
            {
                "action_zh": "生产环境关闭 OCR 同机运行（lite 路径）",
                "saves_approx_gb": "CPU 为主；内存见 §5.4",
                "result_n1_gb": None,
                "tradeoff_zh": "OCR 改串行或分机，避免与 MuMu 抢 CPU",
            },
        ],
    }


def _build_measured_concurrency_levels(
    *,
    matrix: List[Dict[str, Any]],
    experiments: List[Dict[str, Any]],
    pre_baseline: Dict[str, Any],
    matched_devices: int,
    include_ocr: bool,
) -> List[Dict[str, Any]]:
    """仅输出 E1 实测：宿主机固定 matched_devices 台 MuMu 在线，并发度 c∈{1,2,4}。"""
    if matched_devices <= 0:
        return []
    idle_mem_peak = float(
        pre_baseline.get("idle_memory_used_gb_peak")
        or pre_baseline.get("idle_memory_used_gb_avg")
        or 0
    )
    idle_cpu_peak = float(
        pre_baseline.get("idle_cpu_percent_peak")
        or pre_baseline.get("idle_cpu_percent_avg")
        or 0
    )
    rows: List[Dict[str, Any]] = []
    workloads = ["screencap"]
    if include_ocr:
        workloads.append("screencap_ocr")
    for workload in workloads:
        for row in sorted(
            [r for r in matrix if r.get("workload") == workload],
            key=lambda r: int(r.get("concurrency") or 0),
        ):
            c = row.get("concurrency")
            peak_mem = row.get("memory_used_gb_peak")
            rows.append(
                {
                    "workload": workload,
                    "concurrency": c,
                    "mumu_instances_online": matched_devices,
                    "latency_p95_ms": row.get("latency_p95_ms"),
                    "cpu_percent_peak": row.get("cpu_percent_peak"),
                    "cpu_percent_avg": row.get("cpu_percent_avg"),
                    "memory_used_gb_peak": peak_mem,
                    "memory_used_gb_avg": row.get("memory_used_gb_avg"),
                    "cursor_dingtalk": row.get("cursor_dingtalk"),
                    "host_net_of_cursor_dingtalk": row.get("host_net_of_cursor_dingtalk"),
                    "memory_increment_gb": (
                        round(float(peak_mem) - idle_mem_peak, 3)
                        if isinstance(peak_mem, (int, float))
                        else None
                    ),
                    "cpu_increment_vs_idle_peak": (
                        round(float(row["cpu_percent_peak"]) - idle_cpu_peak, 1)
                        if isinstance(row.get("cpu_percent_peak"), (int, float))
                        else None
                    ),
                    "cpu_increment_vs_idle": (
                        round(float(row["cpu_percent_peak"]) - idle_cpu_peak, 1)
                        if isinstance(row.get("cpu_percent_peak"), (int, float))
                        else None
                    ),
                    "data_source": "measured_e1",
                    "note_zh": f"非「{c} 台 MuMu」实验；为 {matched_devices} 台在线时 {c} 路并发",
                }
            )
    lite = _find_exp(experiments, "E1-1")
    if lite and not lite.get("skipped"):
        during = lite.get("host_during") or {}
        peak_mem = during.get("memory_used_gb_peak")
        rows.append(
            {
                "workload": "rpa_lite_open_tongcheng",
                "concurrency": lite.get("device_count"),
                "mumu_instances_online": matched_devices,
                "latency_p95_ms": None,
                "wall_sec": round(float(lite.get("elapsed_ms") or 0) / 1000.0, 1),
                "cpu_percent_peak": during.get("cpu_percent_peak"),
                "cpu_percent_avg": during.get("cpu_percent_avg"),
                "memory_used_gb_peak": peak_mem,
                "memory_used_gb_avg": during.get("memory_used_gb_avg"),
                "cursor_dingtalk": during.get("cursor_dingtalk"),
                "host_net_of_cursor_dingtalk": during.get("host_net_of_cursor_dingtalk"),
                "memory_increment_gb": (
                    round(float(peak_mem) - idle_mem_peak, 3) if isinstance(peak_mem, (int, float)) else None
                ),
                "cpu_increment_vs_idle_peak": (
                    round(float(during["cpu_percent_peak"]) - idle_cpu_peak, 1)
                    if isinstance(during.get("cpu_percent_peak"), (int, float))
                    else None
                ),
                "data_source": "measured_e1_1",
                "note_zh": f"精简 RPA：{matched_devices} 台设备并行（搜索 → 打开游戏）",
            }
        )
    return rows


def _build_full_concurrent_fleet_1_to_10(
    *,
    matrix: List[Dict[str, Any]],
    experiments: List[Dict[str, Any]],
    pre_baseline: Dict[str, Any],
    limits: Dict[str, Any],
    matched_devices: int,
    per_mumu_gb: float,
    include_ocr: bool = True,
) -> List[Dict[str, Any]]:
    """兼容旧字段名：等同 device_memory_plan（不再外推未实测的并发性能）。"""
    return _build_device_memory_plan_1_to_10(
        matrix=matrix,
        experiments=experiments,
        pre_baseline=pre_baseline,
        limits=limits,
        per_mumu_gb=per_mumu_gb,
        matched_devices=matched_devices,
        include_ocr=include_ocr,
    )


def _build_fleet_capacity_1_to_10(
    *,
    matrix: List[Dict[str, Any]],
    experiments: List[Dict[str, Any]],
    pre_baseline: Dict[str, Any],
    cpu_analysis: Dict[str, Any],
    limits: Dict[str, Any],
    per_mumu_gb: float,
    matched_devices: int,
    include_ocr: bool = True,
) -> List[Dict[str, Any]]:
    """1–10 台 MuMu 内存规划（公式推演 + 实测负载增量，无虚构 CPU）。"""
    del cpu_analysis  # 保留签名兼容；CPU 仅见 measured_concurrency_levels
    return _build_device_memory_plan_1_to_10(
        matrix=matrix,
        experiments=experiments,
        pre_baseline=pre_baseline,
        limits=limits,
        per_mumu_gb=per_mumu_gb,
        matched_devices=matched_devices,
        include_ocr=include_ocr,
    )


def _scope_bottlenecks(
    concurrency_matrix: List[Dict[str, Any]],
    limits: Dict[str, Any],
    avail_gb: Any,
) -> List[str]:
    min_avail = limits.get("min_memory_available_gb", 2.0)
    max_mem_pct = limits.get("max_memory_percent", 90.0)
    max_cpu = limits.get("max_cpu_percent_sustained", 85.0)
    bottlenecks: List[str] = []
    if isinstance(avail_gb, (int, float)) and float(avail_gb) < float(min_avail) * 1.5:
        bottlenecks.append("memory_headroom_low_at_start")
    for row in concurrency_matrix:
        peak_pct = row.get("memory_percent_peak")
        if isinstance(peak_pct, (int, float)) and float(peak_pct) >= float(max_mem_pct):
            bottlenecks.append(
                f"memory_percent_peak>={max_mem_pct}_at_{row.get('workload')}_c{row.get('concurrency')}"
            )
        cpu_peak = row.get("cpu_percent_peak")
        if isinstance(cpu_peak, (int, float)) and float(cpu_peak) >= float(max_cpu):
            bottlenecks.append(f"cpu_peak>={max_cpu}_at_{row.get('workload')}_c{row.get('concurrency')}")
    return bottlenecks


def _build_result_scope(
    scope_id: str,
    label_zh: str,
    include_ocr: bool,
    *,
    concurrency_matrix: List[Dict[str, Any]],
    experiments: List[Dict[str, Any]],
    pre_baseline: Dict[str, Any],
    limits: Dict[str, Any],
    per_mumu_gb: float,
    matched_devices: int,
    idle_during: Dict[str, Any],
    host_baseline: Dict[str, Any],
    ocr_benchmark_executed: bool,
) -> Dict[str, Any]:
    scope_matrix = (
        concurrency_matrix
        if include_ocr
        else [r for r in concurrency_matrix if r.get("workload") != "screencap_ocr"]
    )
    cpu_analysis = _build_cpu_analysis(scope_matrix, idle_during, limits)
    avail_gb = host_baseline.get("memory_available_gb")
    bottlenecks = _scope_bottlenecks(scope_matrix, limits, avail_gb)

    workloads_zh = "ADB 截屏 + 精简 RPA（Appium 打开同城游）"
    if include_ocr:
        workloads_zh += " + 截屏+OCR 压测"

    scope: Dict[str, Any] = {
        "scope_id": scope_id,
        "label_zh": label_zh,
        "include_ocr": include_ocr,
        "workloads_zh": workloads_zh,
        "ocr_benchmark_executed": ocr_benchmark_executed if include_ocr else False,
        "cpu_analysis": cpu_analysis,
        "primary_bottleneck": bottlenecks[0] if bottlenecks else "none_observed",
        "bottlenecks": bottlenecks,
    }

    if per_mumu_gb:
        mem_plan = _build_device_memory_plan_1_to_10(
            matrix=scope_matrix,
            experiments=experiments,
            pre_baseline=pre_baseline,
            limits=limits,
            per_mumu_gb=per_mumu_gb,
            matched_devices=matched_devices,
            include_ocr=include_ocr,
        )
        measured = _build_measured_concurrency_levels(
            matrix=scope_matrix,
            experiments=experiments,
            pre_baseline=pre_baseline,
            matched_devices=matched_devices,
            include_ocr=include_ocr,
        )
        scope["device_memory_plan_1_to_10"] = mem_plan
        scope["measured_concurrency_levels"] = measured
        scope["fleet_capacity_1_to_10"] = mem_plan
        scope["full_concurrent_fleet_1_to_10"] = mem_plan
        scope["data_methodology_zh"] = (
            f"内存：待机 = OS预留 + N×单台MuMu({per_mumu_gb}GB实测拆分) + 基础设施；"
            f"负载期 = 待机 + E1实测增量（{matched_devices}台在线、并发≤N）。"
            f"CPU/延迟仅列 measured_concurrency_levels，不外推 N 台设备性能。"
        )

    if include_ocr and not ocr_benchmark_executed:
        scope["ocr_note_zh"] = "E1-2 OCR 压测未执行（配置关闭或设备离线），含 OCR 列为空或仅外推"

    cpu_rows = [r for r in scope_matrix if isinstance(r.get("cpu_percent_peak"), (int, float))]
    if cpu_rows:
        hottest = max(cpu_rows, key=lambda r: float(r["cpu_percent_peak"]))
        scope["hottest_workload"] = hottest.get("workload")
        scope["cpu_percent_peak_observed"] = hottest.get("cpu_percent_peak")

    return scope


def _estimate_capacity(
    *,
    host_baseline: Dict[str, Any],
    concurrency_matrix: List[Dict[str, Any]],
    limits: Dict[str, Any],
    idle_during: Dict[str, Any],
    matched_devices: int,
    experiments: List[Dict[str, Any]],
) -> Dict[str, Any]:
    total_gb = host_baseline.get("memory_total_gb")
    avail_gb = host_baseline.get("memory_available_gb")
    min_avail = limits.get("min_memory_available_gb", 2.0)
    max_mem_pct = limits.get("max_memory_percent", 90.0)
    os_reserve_gb = float(limits.get("os_reserve_memory_gb", 6.0))

    per_mumu_gb = _estimate_per_mumu_memory_gb(host_baseline, matched_devices, os_reserve_gb)
    cpu_analysis = _build_cpu_analysis(concurrency_matrix, idle_during, limits)
    pre_baseline = _derive_pre_experiment_baseline(
        idle_during=idle_during,
        host_baseline=host_baseline,
        matched_devices=matched_devices,
        os_reserve_gb=os_reserve_gb,
        limits=limits,
    )

    estimate: Dict[str, Any] = {
        "memory_total_gb": total_gb,
        "memory_available_at_start_gb": avail_gb,
        "min_memory_available_gb_target": min_avail,
        "max_memory_percent_target": max_mem_pct,
        "os_reserve_memory_gb": os_reserve_gb,
        "per_mumu_memory_gb_estimated": per_mumu_gb,
        "matched_devices_at_measure": matched_devices,
        "cpu_analysis": cpu_analysis,
        "pre_experiment_baseline": pre_baseline,
    }

    if isinstance(avail_gb, (int, float)) and per_mumu_gb:
        headroom = float(avail_gb) - float(min_avail)
        estimate["incremental_memory_per_device_gb_ocr_c1"] = round(
            max(
                0.01,
                float(
                    next(
                        (
                            r.get("memory_used_gb_delta")
                            for r in concurrency_matrix
                            if r.get("workload") == "screencap_ocr" and r.get("concurrency") == 1
                        ),
                        0.01,
                    )
                ),
            ),
            3,
        )
        estimate["estimated_extra_devices_by_memory"] = max(0, int(headroom / per_mumu_gb))
        estimate["max_mumu_on_current_host_by_memory"] = max(
            0, int((float(total_gb or 0) * float(max_mem_pct) / 100.0 - os_reserve_gb) / per_mumu_gb)
        )
    else:
        estimate["estimated_extra_devices_by_memory"] = None
        estimate["note"] = "need host memory snapshot with matched devices"

    cpu_peak_rows = [
        r for r in concurrency_matrix if isinstance(r.get("cpu_percent_peak"), (int, float))
    ]
    if cpu_peak_rows:
        hottest = max(cpu_peak_rows, key=lambda r: float(r["cpu_percent_peak"]))
        estimate["hottest_workload"] = hottest.get("workload")
        estimate["hottest_concurrency"] = hottest.get("concurrency")
        estimate["cpu_percent_peak_observed"] = hottest.get("cpu_percent_peak")

    lite = _find_exp(experiments, "E1-1")
    if lite and not lite.get("skipped"):
        during = lite.get("host_during") or {}
        estimate["rpa_lite_measured"] = {
            "success_count": lite.get("success_count"),
            "device_count": lite.get("device_count"),
            "elapsed_ms": lite.get("elapsed_ms"),
            "cpu_percent_peak": during.get("cpu_percent_peak"),
            "cpu_percent_avg": during.get("cpu_percent_avg"),
            "memory_percent_peak": during.get("memory_percent_peak"),
        }

    if per_mumu_gb:
        ocr_exp = _find_exp(experiments, "E1-2")
        ocr_ran = bool(ocr_exp and not ocr_exp.get("skipped"))
        estimate["configuration_profiles"] = _build_configuration_profiles(
            host_baseline=host_baseline,
            matched_devices=matched_devices,
            per_mumu_gb=per_mumu_gb,
            os_reserve_gb=os_reserve_gb,
            limits=limits,
            cpu_analysis=cpu_analysis,
        )
        common = dict(
            concurrency_matrix=concurrency_matrix,
            experiments=experiments,
            pre_baseline=pre_baseline,
            limits=limits,
            per_mumu_gb=per_mumu_gb,
            matched_devices=matched_devices,
            idle_during=idle_during,
            host_baseline=host_baseline,
        )
        estimate["result_scopes"] = {
            "no_ocr": _build_result_scope(
                "no_ocr",
                "当前业务路径（精简 RPA + 截屏，无 OCR）",
                False,
                ocr_benchmark_executed=False,
                **common,
            ),
            "with_ocr": _build_result_scope(
                "with_ocr",
                "含 OCR 压测（全量 RPA 参考路径）",
                True,
                ocr_benchmark_executed=ocr_ran,
                **common,
            ),
        }
        estimate["fleet_capacity_1_to_10"] = estimate["result_scopes"]["no_ocr"]["fleet_capacity_1_to_10"]
        estimate["full_concurrent_fleet_1_to_10"] = estimate["result_scopes"]["no_ocr"]["full_concurrent_fleet_1_to_10"]
        estimate["memory_planning_guide"] = _build_memory_planning_guide(
            pre_baseline=pre_baseline,
            limits=limits,
            per_mumu_gb=per_mumu_gb,
        )

    bottlenecks: List[str] = []
    if isinstance(avail_gb, (int, float)) and float(avail_gb) < float(min_avail) * 1.5:
        bottlenecks.append("memory_headroom_low_at_start")
    for row in concurrency_matrix:
        peak_pct = row.get("memory_percent_peak")
        if isinstance(peak_pct, (int, float)) and float(peak_pct) >= float(max_mem_pct):
            bottlenecks.append(f"memory_percent_peak>={max_mem_pct}_at_{row.get('workload')}_c{row.get('concurrency')}")
        cpu_peak = row.get("cpu_percent_peak")
        max_cpu = limits.get("max_cpu_percent_sustained", 85.0)
        if isinstance(cpu_peak, (int, float)) and float(cpu_peak) >= float(max_cpu):
            bottlenecks.append(f"cpu_peak>={max_cpu}_at_{row.get('workload')}_c{row.get('concurrency')}")
    estimate["bottlenecks"] = bottlenecks
    estimate["primary_bottleneck"] = bottlenecks[0] if bottlenecks else "none_observed"
    return estimate


def _build_container_scheme_comparison(e2: Optional[Dict[str, Any]]) -> List[Dict[str, Any]]:
    if not e2 or e2.get("skipped"):
        return []
    rows: List[Dict[str, Any]] = []
    baseline_host_mem_delta: Optional[float] = None
    baseline_docker_mem: float = 0.0
    for item in e2.get("scheme_results") or []:
        if item.get("scheme_id") == "host_baseline" and not item.get("skipped"):
            baseline_host_mem_delta = (item.get("host_delta") or {}).get("memory_used_gb_delta")
            if isinstance(baseline_host_mem_delta, (int, float)):
                baseline_host_mem_delta = float(baseline_host_mem_delta)

    for item in e2.get("scheme_results") or []:
        if item.get("skipped"):
            continue
        host_delta = item.get("host_delta") or {}
        host_during = item.get("host_during") or {}
        mem_delta = host_delta.get("memory_used_gb_delta")
        docker_mem = item.get("docker_memory_gb_estimated")
        mem_delta_f = float(mem_delta) if isinstance(mem_delta, (int, float)) else None
        docker_mem_f = float(docker_mem) if isinstance(docker_mem, (int, float)) else None
        vs_baseline = None
        if baseline_host_mem_delta is not None and mem_delta_f is not None:
            vs_baseline = round(mem_delta_f - baseline_host_mem_delta, 3)
        rows.append(
            {
                "scheme_id": item.get("scheme_id"),
                "label_zh": item.get("label_zh"),
                "containers_zh": item.get("containers_zh"),
                "probe_ok": item.get("probe_ok"),
                "deploy_ms": item.get("deploy_ms"),
                "adb_probe_ms": item.get("adb_probe_ms"),
                "appium_probe_ms": item.get("appium_probe_ms"),
                "redis_probe_ok": item.get("redis_probe_ok"),
                "host_cpu_peak": host_during.get("cpu_percent_peak"),
                "host_mem_delta_gb": mem_delta,
                "host_mem_peak_gb": host_during.get("memory_used_gb_peak"),
                "docker_memory_gb": docker_mem,
                "container_count": item.get("container_count", 0 if item.get("scheme_id") == "host_baseline" else None),
                "vs_host_baseline_mem_delta_gb": vs_baseline,
            }
        )
    return rows



def build_resource_analysis(report: Dict[str, Any], cfg: BenchmarkConfig) -> Dict[str, Any]:
    limits = dict((cfg.raw.get("resource_limits") or {}))
    experiments = report.get("experiments") or []
    host_baseline = report.get("host") or {}
    idle_during = ((report.get("isolation") or {}).get("idle_during")) or {}

    matrix: List[Dict[str, Any]] = []
    scap = _find_exp(experiments, "E1-4b")
    ocr = _find_exp(experiments, "E1-2")
    if scap and not scap.get("skipped"):
        matrix.extend(_level_resource_rows(scap, workload="screencap", idle_during=idle_during))
    if ocr and not ocr.get("skipped"):
        matrix.extend(_level_resource_rows(ocr, workload="screencap_ocr", idle_during=idle_during))

    container_scale: List[Dict[str, Any]] = []
    e2 = _find_exp(experiments, "E2-docker")
    if e2 and e2.get("scale_levels"):
        for level in e2.get("scale_levels") or []:
            if not isinstance(level, dict):
                continue
            container_scale.append(
                {
                    "worker_replicas": level.get("replicas"),
                    "probe_ok": level.get("probe_ok"),
                    "memory_used_gb_delta": (level.get("host_delta") or {}).get("memory_used_gb_delta"),
                    "cpu_percent_peak": (level.get("host_during") or {}).get("cpu_percent_peak"),
                    "memory_used_gb_peak": (level.get("host_during") or {}).get("memory_used_gb_peak"),
                    "docker_stats": level.get("docker_stats"),
                }
            )

    container_scheme_comparison = _build_container_scheme_comparison(e2)

    per_experiment: List[Dict[str, Any]] = []
    for exp in experiments:
        cost = exp.get("resource_cost")
        delta = exp.get("host_delta")
        during = exp.get("host_during")
        if not cost and not delta and not during:
            continue
        per_experiment.append(
            {
                "id": exp.get("id"),
                "name": exp.get("name"),
                "resource_cost": cost,
                "host_delta": delta,
                "host_during": during,
            }
        )

    matched_devices = int((report.get("summary") or {}).get("matched_device_count") or 0)
    if not matched_devices:
        for exp in experiments:
            if exp.get("id") == "E0-1b":
                matched_devices = int(exp.get("matched_count") or 0)
                break

    capacity = _estimate_capacity(
        host_baseline=host_baseline,
        concurrency_matrix=matrix,
        limits=limits,
        idle_during=idle_during,
        matched_devices=matched_devices,
        experiments=experiments,
    )

    measured_levels: List[Dict[str, Any]] = []
    scopes = capacity.get("result_scopes") or {}
    if isinstance(scopes, dict):
        for scope in scopes.values():
            if isinstance(scope, dict):
                measured_levels.extend(scope.get("measured_concurrency_levels") or [])

    peak_summary = {
        "method_zh": "净增量 = 各 workload 宿主机峰值 − 压测前 20s 空闲峰值",
        "idle_baseline_peak": {
            "cpu_percent_peak": idle_during.get("cpu_percent_peak"),
            "memory_used_gb_peak": idle_during.get("memory_used_gb_peak"),
            "memory_percent_peak": idle_during.get("memory_percent_peak"),
            "memory_available_gb_min": idle_during.get("memory_available_gb_min"),
        },
        "workloads": [
            {
                "workload": row.get("workload"),
                "concurrency": row.get("concurrency"),
                "cpu_percent_peak": row.get("cpu_percent_peak"),
                "cpu_percent_avg": row.get("cpu_percent_avg"),
                    "memory_used_gb_peak": row.get("memory_used_gb_peak"),
                    "memory_used_gb_avg": row.get("memory_used_gb_avg"),
                    "cursor_dingtalk": row.get("cursor_dingtalk"),
                    "host_net_of_cursor_dingtalk": row.get("host_net_of_cursor_dingtalk"),
                    "cpu_increment_vs_idle_peak": row.get("cpu_increment_vs_idle_peak"),
                "memory_increment_gb": row.get("memory_increment_gb"),
                "latency_p95_ms": row.get("latency_p95_ms"),
                "wall_sec": row.get("wall_sec"),
            }
            for row in measured_levels
        ],
    }

    vs_desktop_summary: Dict[str, Any] | None = None
    try:
        from startup_verify.benchmark.desktop_baseline import build_vs_desktop_summary, load_desktop_baseline

        desktop = load_desktop_baseline()
        vs_desktop_summary = build_vs_desktop_summary(
            desktop=desktop,
            isolation=report.get("isolation") or {},
            measured_levels=measured_levels,
            scale_round=report.get("scale_round"),
        )
    except FileNotFoundError:
        vs_desktop_summary = {
            "available": False,
            "reason": "host_baseline_desktop.json 未找到，请先运行 collect_desktop_baseline.py",
        }

    from startup_verify.benchmark.scheme_reports import build_scheme_reports

    scheme_reports = build_scheme_reports(
        report,
        cfg,
        capacity=capacity,
        matrix=matrix,
        scheme_rows=container_scheme_comparison,
        vs_desktop=vs_desktop_summary,
    )

    return {
        "purpose_zh": "容器数量与性能调研的核心维度：宿主机 CPU/内存损耗与并发/容器副本关系",
        "resource_limits": limits,
        "isolation_idle": report.get("isolation"),
        "baseline_host": host_baseline,
        "suite_host_delta": report.get("host_suite_delta"),
        "concurrency_resource_matrix": matrix,
        "container_worker_scale": container_scale,
        "container_scheme_comparison": container_scheme_comparison,
        "per_experiment_resources": per_experiment,
        "capacity_estimate": capacity,
        "scheme_reports": scheme_reports,
        "peak_increment_summary": peak_summary,
        "vs_desktop_baseline": vs_desktop_summary,
    }
