# -*- coding: utf-8 -*-
"""按控制变量法生成各方案：实验条件 + CPU/内存 + 1～10 容量 + 优缺点模板。"""
from __future__ import annotations

from typing import Any, Dict, List, Optional

from startup_verify.benchmark.config import BenchmarkConfig
from startup_verify.benchmark.resource_analysis import (
    _build_device_memory_plan_1_to_10,
    _worker_replicas_for_devices,
)

# 全方案统一的固定 workload（控制变量 — 不变）
STANDARD_WORKLOADS = [
    {"id": "screencap", "label_zh": "ADB 截屏", "concurrency_levels": [1, 2, 4]},
    {"id": "screencap_ocr", "label_zh": "截屏 + OCR", "concurrency_levels": [1, 2, 4]},
    {"id": "rpa_lite", "label_zh": "精简 RPA（同城打开）", "concurrency_levels": ["全设备并行"]},
]

# 横向对比评分维度（实验后人工/半自动填分，1～5）
COMPARISON_CRITERIA = [
    {"id": "resource_efficiency", "label_zh": "资源效率", "desc_zh": "同等设备数下 CPU/内存占用更低"},
    {"id": "deploy_simplicity", "label_zh": "部署简易度", "desc_zh": "Windows 本机可落地、依赖少、排错容易"},
    {"id": "scale_1_to_10", "label_zh": "规模扩展", "desc_zh": "1～10 台设备线性扩容能力与上限"},
    {"id": "rpa_performance", "label_zh": "RPA 性能", "desc_zh": "截屏/OCR/流程延迟与成功率"},
    {"id": "stability", "label_zh": "稳定性", "desc_zh": "长稳运行、重启/崩溃频率"},
    {"id": "ops_cost", "label_zh": "运维成本", "desc_zh": "许可、云租、人力运维综合 TCO"},
]


def _find_exp_id(experiments: List[Dict[str, Any]], exp_id: str) -> Optional[Dict[str, Any]]:
    for item in experiments:
        if item.get("id") == exp_id:
            return item
    return None


def _scheme_defs() -> List[Dict[str, Any]]:
    """各组合方案参数。per_device_gb / cpu 斜率：实测或架构参考（非实测会标注）。"""
    return [
        {
            "scheme_id": "S1_mumu_appium",
            "title_zh": "Windows + MuMu + 宿主机 Appium",
            "components_zh": "Win10/11 · MuMu · Appium:4723 · 无 Docker",
            "host_layer": "Windows",
            "device_layer": "MuMu 商业模拟器",
            "orchestration_layer": "宿主机 Appium",
            "data_tier": "measured_partial",
            "experiment_phase": "E0/E1",
            "experiment_status": "partial",
            "include_appium": True,
            "include_worker": False,
            "include_wsl_overhead_gb": 0.0,
            "per_device_gb_source": "measured_mumu_idle",
            "cpu_inference": "measured_e1_screencap_rpa",
            "prerequisites_zh": [
                "宿主机：Windows（硬件见 §2 固定量）",
                "开启目标数量 MuMu，adb connect；**关闭** Redroid/Waydroid/其他模拟器",
                "Appium 4723 宿主机运行；**不启动** Docker Worker",
            ],
            "hypothesis_zh": "最简路径，编排开销最小，适合 POC 与 4 路以内并发",
        },
        {
            "scheme_id": "S2_mumu_worker",
            "title_zh": "Windows + MuMu + Appium + Docker Worker",
            "components_zh": "Win · MuMu · Appium:4723 · Worker×N（Docker Desktop）",
            "host_layer": "Windows",
            "device_layer": "MuMu 商业模拟器",
            "orchestration_layer": "Appium + Docker Worker",
            "data_tier": "measured",
            "experiment_phase": "E0/E1/E2",
            "experiment_status": "partial",
            "include_appium": True,
            "include_worker": True,
            "include_wsl_overhead_gb": 0.0,
            "per_device_gb_source": "measured_mumu_idle",
            "cpu_inference": "measured_e1_screencap_rpa",
            "prerequisites_zh": [
                "同 S1，另启动 Docker Desktop + Worker 容器",
                "Worker 仅编排，Android 仍在 MuMu 宿主机",
            ],
            "hypothesis_zh": "生产编排与 EngineCore 对齐，量化 Worker 额外内存/CPU",
        },
        {
            "scheme_id": "S3_mumu_full_docker",
            "title_zh": "Windows + MuMu + Worker + Appium容器 + Redis",
            "components_zh": "Win · MuMu · Appium:4724(容器) · Worker · Redis",
            "host_layer": "Windows",
            "device_layer": "MuMu 商业模拟器",
            "orchestration_layer": "全容器栈（Worker+Appium+Redis）",
            "data_tier": "measured_partial",
            "experiment_phase": "E2 stack_*",
            "experiment_status": "pending",
            "include_appium": True,
            "include_worker": True,
            "include_redis_gb": 0.05,
            "include_wsl_overhead_gb": 0.0,
            "per_device_gb_source": "measured_mumu_idle",
            "cpu_inference": "measured_e1_screencap_rpa",
            "extra_infra_gb": 0.15,
            "prerequisites_zh": [
                "同 S2，另启动 Appium 容器(4724) + Redis",
                "需 Docker Desktop 运行；E2 压测对比各容器组合",
            ],
            "hypothesis_zh": "编排层完全容器化，便于多机扩展，但 Docker 额外开销",
        },
        {
            "scheme_id": "S4_wsl2_redroid",
            "title_zh": "Windows + WSL2 + Redroid（容器 Android）",
            "components_zh": "Win · WSL2 定制内核(binder) · Docker · Redroid×N",
            "host_layer": "Windows + WSL2",
            "device_layer": "Redroid（Docker 内 Android）",
            "orchestration_layer": "Appium + Worker",
            "data_tier": "reference_only",
            "experiment_phase": "E3-wsl2",
            "experiment_status": "pending",
            "include_appium": True,
            "include_worker": True,
            "include_wsl_overhead_gb": 2.0,
            "per_device_gb": 1.2,
            "per_device_gb_source": "redroid_default_2gb_架构参考(非本机实测)",
            "cpu_inference": "reference_redroid_15pct_per_instance",
            "cpu_slope_pct_per_device": 15.0,
            "prerequisites_zh": [
                "**关闭 MuMu**；启用 WSL2 + 定制内核(binder)",
                "Docker 内启动 Redroid×N；独立采一轮空闲基线",
            ],
            "hypothesis_zh": "Windows 上跑容器化 Android，密度可能优于 MuMu，但 WSL2 复杂度高",
        },
        {
            "scheme_id": "S5_wsl2_waydroid",
            "title_zh": "Windows + WSL2 + Waydroid",
            "components_zh": "Win · WSL2 · Waydroid session×N",
            "host_layer": "Windows + WSL2",
            "device_layer": "Waydroid",
            "orchestration_layer": "Appium + Worker",
            "data_tier": "reference_only",
            "experiment_phase": "E3-wsl2-waydroid",
            "experiment_status": "pending",
            "include_appium": True,
            "include_worker": True,
            "include_wsl_overhead_gb": 2.5,
            "per_device_gb": 1.5,
            "per_device_gb_source": "waydroid_社区参考(非本机实测)",
            "cpu_inference": "reference_waydroid_20pct_per_instance",
            "cpu_slope_pct_per_device": 20.0,
            "prerequisites_zh": [
                "**关闭 MuMu**；WSL2 内配置 Waydroid（systemd/binder）",
                "独立采一轮空闲基线（含 WSL2 + Waydroid 待机）",
            ],
            "hypothesis_zh": "轻量 Android 容器，WSL2 路径稳定性待验证",
        },
        {
            "scheme_id": "S6_linux_redroid",
            "title_zh": "Linux + Redroid×N + Worker（生产向 Android 容器）",
            "components_zh": "Linux KVM · privileged Docker · Redroid · Worker",
            "host_layer": "Linux（裸机/KVM）",
            "device_layer": "Redroid",
            "orchestration_layer": "Appium + Worker",
            "data_tier": "reference_only",
            "experiment_phase": "E3-linux-redroid",
            "experiment_status": "pending",
            "include_appium": True,
            "include_worker": True,
            "include_wsl_overhead_gb": 0.0,
            "os_reserve_gb_override": 4.0,
            "per_device_gb": 1.0,
            "per_device_gb_source": "redroid_官方默认_1GB_架构参考",
            "cpu_inference": "reference_redroid_15pct_per_instance",
            "cpu_slope_pct_per_device": 15.0,
            "prerequisites_zh": [
                "Linux 实验机（可与 Windows 分机）；**无 MuMu**",
                "privileged Docker + Redroid 官方镜像",
            ],
            "hypothesis_zh": "生产级 Android-in-Docker，密度与资源优于 Windows+MuMu",
        },
        {
            "scheme_id": "S7_linux_waydroid",
            "title_zh": "Linux + Waydroid×N + Worker",
            "components_zh": "Linux · Waydroid · Appium · Worker",
            "host_layer": "Linux",
            "device_layer": "Waydroid",
            "orchestration_layer": "Appium + Worker",
            "data_tier": "reference_only",
            "experiment_phase": "E3-linux-waydroid",
            "experiment_status": "pending",
            "include_appium": True,
            "include_worker": True,
            "per_device_gb": 1.5,
            "per_device_gb_source": "waydroid_架构参考",
            "cpu_slope_pct_per_device": 20.0,
            "cpu_inference": "reference_waydroid_20pct_per_instance",
            "prerequisites_zh": [
                "Linux 实验机；Waydroid 官方支持环境",
                "**关闭 MuMu**；独立基线",
            ],
            "hypothesis_zh": "Waydroid 在原生 Linux 上比 WSL2 更可靠",
        },
        {
            "scheme_id": "S8_aliyun_cloud",
            "title_zh": "Windows + 阿里云云真机/云手机",
            "components_zh": "Win 编排机 · 阿里云远程 Android · API/ADB 隧道",
            "host_layer": "Windows（编排机）",
            "device_layer": "阿里云云真机/云手机",
            "orchestration_layer": "Worker + 云 API",
            "data_tier": "reference_only",
            "experiment_phase": "E4-aliyun",
            "experiment_status": "pending",
            "include_appium": False,
            "include_worker": True,
            "local_android": False,
            "per_device_gb": 0.0,
            "orchestrator_base_gb": 3.0,
            "per_device_gb_source": "Android在云端_本地仅编排",
            "cpu_slope_pct_per_device": 3.0,
            "cpu_inference": "local_orchestrator_only",
            "prerequisites_zh": [
                "**关闭本地所有 Android 运行时**（MuMu/Redroid/Waydroid）",
                "阿里云实例就绪；测网络延迟与 API 稳定性",
            ],
            "hypothesis_zh": "本地零 Android 内存，弹性好；受网络与云租成本约束",
        },
        {
            "scheme_id": "S9_wetest_cloud",
            "title_zh": "Windows + WeTest 云测设备",
            "components_zh": "Win 编排机 · WeTest 设备池 · OpenAPI",
            "host_layer": "Windows（编排机）",
            "device_layer": "WeTest 云设备池",
            "orchestration_layer": "Worker + WeTest OpenAPI",
            "data_tier": "reference_only",
            "experiment_phase": "E4-wetest",
            "experiment_status": "pending",
            "include_appium": False,
            "include_worker": True,
            "local_android": False,
            "per_device_gb": 0.0,
            "orchestrator_base_gb": 3.0,
            "per_device_gb_source": "设备在 WeTest 云端",
            "cpu_slope_pct_per_device": 3.0,
            "cpu_inference": "local_orchestrator_only",
            "prerequisites_zh": [
                "**关闭本地 Android 运行时**",
                "WeTest 账号与设备池；测 OpenAPI 延迟",
            ],
            "hypothesis_zh": "托管设备池快速验证；厂商锁定与并发配额待评估",
        },
    ]


def _experiment_rows_for_mumu(
    *,
    experiments: List[Dict[str, Any]],
    matrix: List[Dict[str, Any]],
    scheme_id: str,
    scheme_rows: List[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    idle_mem = None
    iso = None
    for row in matrix:
        rows.append(
            {
                "workload": row.get("workload"),
                "concurrency": row.get("concurrency"),
                "cpu_peak_pct": row.get("cpu_percent_peak"),
                "cpu_avg_pct": row.get("cpu_percent_avg"),
                "memory_peak_gb": row.get("memory_used_gb_peak"),
                "memory_delta_gb": (row.get("net_resource_cost") or {}).get("memory_used_gb_delta"),
                "latency_p95_ms": row.get("latency_p95_ms"),
                "source": "E1 实测",
            }
        )
    lite = _find_exp_id(experiments, "E1-1")
    if lite and not lite.get("skipped"):
        during = lite.get("host_during") or {}
        rows.append(
            {
                "workload": "rpa_lite",
                "concurrency": lite.get("device_count"),
                "cpu_peak_pct": during.get("cpu_percent_peak"),
                "cpu_avg_pct": during.get("cpu_percent_avg"),
                "memory_peak_gb": during.get("memory_used_gb_peak"),
                "memory_delta_gb": (lite.get("host_delta") or {}).get("memory_used_gb_delta"),
                "latency_p95_ms": None,
                "wall_sec": round(float(lite.get("elapsed_ms") or 0) / 1000, 1),
                "source": "E1-1 实测",
            }
        )
    if scheme_id in ("S2_mumu_worker", "S3_mumu_full_docker") and scheme_rows:
        for sr in scheme_rows:
            if sr.get("skipped"):
                continue
            rows.append(
                {
                    "workload": f"docker_{sr.get('scheme_id', 'worker')}",
                    "concurrency": sr.get("container_count"),
                    "cpu_peak_pct": sr.get("host_cpu_peak"),
                    "cpu_avg_pct": None,
                    "memory_peak_gb": None,
                    "memory_delta_gb": sr.get("host_mem_delta_gb"),
                    "docker_memory_gb": sr.get("docker_memory_gb"),
                    "probe_ok": sr.get("probe_ok"),
                    "source": "E2 实测",
                }
            )
    return rows


def _experiment_status_label(status: str, data_tier: str) -> str:
    mapping = {
        "done": "已完成",
        "partial": "部分完成",
        "pending": "待实验",
    }
    if status in mapping:
        return mapping[status]
    if data_tier == "reference_only":
        return "待实验"
    if data_tier == "measured":
        return "部分完成"
    return "部分完成"


def _build_experiment_conditions(
    scheme: Dict[str, Any],
    *,
    host: Dict[str, Any],
    pre_baseline: Dict[str, Any],
    matched_devices: int,
    is_mumu: bool,
) -> Dict[str, Any]:
    """每方案独立的实验条件（控制变量法中「该轮次的变量状态」）。"""
    if is_mumu and matched_devices > 0 and pre_baseline:
        return {
            "recorded": True,
            "host_hardware_zh": (
                f"{host.get('platform', 'Windows')} · "
                f"{host.get('cpu_count_logical', '?')} 逻辑核 · "
                f"总内存 {host.get('memory_total_gb', '?')} GB"
            ),
            "device_layer_state_zh": f"MuMu ×{matched_devices} 在线（本轮实测）",
            "other_android_runtime_zh": "应关闭 Redroid/Waydroid/其他模拟器（本轮仅 MuMu）",
            "idle_baseline_zh": (
                f"压测前 20s 空闲：CPU 均值 {pre_baseline.get('idle_cpu_percent_avg', '—')}% · "
                f"内存 {pre_baseline.get('idle_memory_used_gb_avg', '—')} GB"
            ),
            "per_device_idle_gb": pre_baseline.get("per_mumu_idle_memory_gb"),
            "measured_device_count": matched_devices,
            "note_zh": "条件仅适用于 MuMu 方案 S1～S3；非 MuMu 方案须单独开一轮实验",
        }
    return {
        "recorded": False,
        "host_hardware_zh": (
            f"{host.get('platform', '—')} · "
            f"{host.get('cpu_count_logical', '?')} 逻辑核 · "
            f"总内存 {host.get('memory_total_gb', '?')} GB（硬件固定量，各轮一致）"
        ),
        "device_layer_state_zh": f"待按方案启动：{scheme.get('device_layer', '—')}",
        "other_android_runtime_zh": "须关闭与本方案无关的 Android 运行时（见下方实验前置）",
        "idle_baseline_zh": "待该方案首轮实验前采集 20s 空闲基线",
        "per_device_idle_gb": None,
        "measured_device_count": None,
        "note_zh": f"尚未执行 {scheme.get('experiment_phase', '—')}",
    }


def _default_evaluation(scheme: Dict[str, Any]) -> Dict[str, Any]:
    status = scheme.get("experiment_status", "pending")
    has_data = scheme.get("data_tier") in ("measured", "measured_partial")
    return {
        "experiment_status": status,
        "status_label_zh": _experiment_status_label(status, scheme.get("data_tier", "")),
        "pros_zh": [] if not has_data else ["（实验后填写）"],
        "cons_zh": [] if not has_data else ["（实验后填写）"],
        "scores": {c["id"]: None for c in COMPARISON_CRITERIA},
        "weighted_total": None,
        "verdict_zh": None,
        "reviewer_notes_zh": "",
    }


def _build_held_constant(report: Dict[str, Any], cfg: BenchmarkConfig) -> Dict[str, Any]:
    host = report.get("host") or {}
    limits = dict((cfg.raw.get("resource_limits") or {}))
    workloads = "\n".join(
        f"- **{w['label_zh']}**（`{w['id']}`）并发 {w['concurrency_levels']}"
        for w in STANDARD_WORKLOADS
    )
    return {
        "method_zh": (
            "每次只改变「设备层 + 编排层」组合，其余条件保持一致；"
            "不同方案 **不得共用** 同一轮实验的 CPU/内存数字（MuMu 数据不能代入 Waydroid）。"
        ),
        "host_hardware": {
            "platform": host.get("platform"),
            "cpu_logical": host.get("cpu_count_logical"),
            "memory_total_gb": host.get("memory_total_gb"),
            "note_zh": "各方案对比时优先使用同一台物理机；换机器须重采该方案基线",
        },
        "workloads_zh": workloads,
        "device_count_range": "N = 1～10 台移动设备",
        "resource_limits": limits,
        "isolation_zh": "每方案实验前：关闭无关 Android 运行时 → 20s 空闲基线 → 标准 workload 压测",
    }


def _build_variable_matrix(schemes: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    rows = []
    for s in schemes:
        rows.append(
            {
                "scheme_id": s.get("scheme_id"),
                "title_zh": s.get("title_zh"),
                "host_layer": s.get("host_layer"),
                "device_layer": s.get("device_layer"),
                "orchestration_layer": s.get("orchestration_layer"),
                "experiment_status": s.get("evaluation", {}).get("status_label_zh"),
            }
        )
    return rows


def _build_comparison_matrix(schemes: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    rows = []
    for s in schemes:
        ev = s.get("evaluation") or {}
        scores = ev.get("scores") or {}
        row: Dict[str, Any] = {
            "scheme_id": s.get("scheme_id"),
            "title_short": s.get("title_zh", "")[:28],
            "status": ev.get("status_label_zh"),
            "weighted_total": ev.get("weighted_total"),
        }
        for c in COMPARISON_CRITERIA:
            row[c["id"]] = scores.get(c["id"])
        rows.append(row)
    return rows


def _build_conclusion(schemes: List[Dict[str, Any]]) -> Dict[str, Any]:
    done = sum(1 for s in schemes if (s.get("evaluation") or {}).get("experiment_status") == "done")
    partial = sum(
        1 for s in schemes if (s.get("evaluation") or {}).get("experiment_status") == "partial"
    )
    pending = len(schemes) - done - partial
    winner = next((s for s in schemes if (s.get("evaluation") or {}).get("verdict_zh")), None)
    return {
        "status": "pending" if pending > 0 or not winner else "ready",
        "status_zh": "待全部方案实验完成后评定" if pending > 0 or not winner else "可输出最终结论",
        "completed_count": done,
        "partial_count": partial,
        "pending_count": pending,
        "winner_scheme_id": winner.get("scheme_id") if winner else None,
        "winner_title_zh": winner.get("title_zh") if winner else None,
        "summary_zh": (
            f"已完成 {done} / 部分 {partial} / 待实验 {pending}。"
            "请按 §4 实验路线逐方案补测，填写优缺点与评分后更新综合结论。"
        ),
    }


def _capacity_row_for_scheme_n(
    n: int,
    *,
    scheme: Dict[str, Any],
    pre_baseline: Dict[str, Any],
    limits: Dict[str, Any],
    per_mumu_measured: Optional[float],
    idle_cpu_avg: float,
    sc_slope: Optional[float],
    rpa_cpu_at_4: Optional[float],
    matched_devices: int,
    mumu_load_plan: Optional[Dict[str, Any]],
    host_logical_cpu: int,
) -> Dict[str, Any]:
    os_gb = float(scheme.get("os_reserve_gb_override") or pre_baseline.get("os_and_services_memory_gb") or 6.0)
    if scheme.get("per_device_gb_source") == "measured_mumu_idle" and per_mumu_measured:
        per_dev = float(per_mumu_measured)
        per_src = f"实测拆分 {per_dev} GB/台 MuMu"
    else:
        per_dev = float(scheme.get("per_device_gb") or 0)
        per_src = scheme.get("per_device_gb_source") or "架构参考"

    appium_gb = 0.35 if scheme.get("include_appium") else 0.0
    worker_gb = 0.2 * _worker_replicas_for_devices(n) if scheme.get("include_worker") else 0.0
    extra = float(scheme.get("extra_infra_gb") or 0) + float(scheme.get("include_redis_gb") or 0)
    wsl_gb = float(scheme.get("include_wsl_overhead_gb") or 0)
    orch_base = float(scheme.get("orchestrator_base_gb") or 0)

    if scheme.get("local_android") is False:
        device_mem = round(n * 0.05, 2)
        idle_gb = round(orch_base + device_mem + worker_gb + wsl_gb, 2)
    else:
        device_mem = round(n * per_dev, 2)
        idle_gb = round(os_gb + device_mem + appium_gb + worker_gb + extra + wsl_gb, 2)

    min_avail = float(limits.get("min_memory_available_gb", 2.0))
    max_pct = float(limits.get("max_memory_percent", 90.0)) / 100.0
    max_cpu = float(limits.get("max_cpu_percent_sustained", 85.0))

    load_mem_inc: Optional[float] = None
    load_mem_src = "—"
    if mumu_load_plan and scheme.get("per_device_gb_source") == "measured_mumu_idle":
        if n <= matched_devices:
            load_mem_inc = mumu_load_plan.get("load_memory_increment_gb")
            load_mem_src = mumu_load_plan.get("load_increment_source") or "E1 实测增量"
    elif scheme.get("data_tier") == "reference_only" and per_dev > 0:
        load_mem_inc = round(per_dev * 0.05 * n, 3)
        load_mem_src = "架构参考：每实例约 5% 动态内存（待 E3/E4 实测替换）"

    mem_under_load = round(idle_gb + float(load_mem_inc or 0), 2) if load_mem_inc is not None else None
    rec_mem_idle = round((idle_gb + min_avail) / max_pct, 1)
    rec_mem_load = (
        round((mem_under_load + min_avail) / max_pct, 1) if mem_under_load is not None else None
    )
    rec_mem = rec_mem_load or rec_mem_idle

    cpu_peak: Optional[float] = None
    cpu_src = "待实测"
    if scheme.get("cpu_inference", "").startswith("measured") and sc_slope is not None:
        cap_n = min(n, matched_devices) if matched_devices else n
        cpu_peak = round(min(100.0, idle_cpu_avg + float(sc_slope) * cap_n), 1)
        if rpa_cpu_at_4 and n >= 4:
            cpu_peak = max(cpu_peak, float(rpa_cpu_at_4))
        cpu_src = f"E1 截屏斜率 {sc_slope}%/路 + RPA@4 实测"
    elif scheme.get("cpu_slope_pct_per_device") is not None:
        cpu_peak = round(
            min(100.0, idle_cpu_avg + float(scheme["cpu_slope_pct_per_device"]) * n),
            1,
        )
        cpu_src = f"架构参考斜率 {scheme['cpu_slope_pct_per_device']}%/台（待实测）"

    rec_cpu_logical: Optional[int] = None
    if isinstance(cpu_peak, (int, float)) and cpu_peak > 0:
        rec_cpu_logical = max(4, int((float(cpu_peak) / max_cpu) * host_logical_cpu) + 1)

    return {
        "device_count": n,
        "memory_idle_gb": idle_gb,
        "memory_under_load_gb": mem_under_load,
        "recommended_memory_gb": rec_mem,
        "recommended_memory_idle_gb": rec_mem_idle,
        "load_memory_increment_gb": load_mem_inc,
        "memory_data_source": per_src,
        "load_memory_source": load_mem_src,
        "cpu_peak_pct_estimated": cpu_peak,
        "cpu_data_source": cpu_src,
        "recommended_cpu_logical": rec_cpu_logical,
    }


def build_scheme_reports(
    report: Dict[str, Any],
    cfg: BenchmarkConfig,
    *,
    capacity: Dict[str, Any],
    matrix: List[Dict[str, Any]],
    scheme_rows: List[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    limits = dict((cfg.raw.get("resource_limits") or {}))
    experiments = report.get("experiments") or []
    pre_baseline = capacity.get("pre_experiment_baseline") or {}
    cpu_analysis = capacity.get("cpu_analysis") or {}
    host = report.get("host") or {}

    matched = int((report.get("summary") or {}).get("matched_device_count") or 0)
    if not matched:
        for exp in experiments:
            if exp.get("id") == "E0-1b":
                matched = int(exp.get("matched_count") or 0)

    per_mumu = capacity.get("per_mumu_memory_gb_estimated")
    idle_cpu = float(cpu_analysis.get("idle_cpu_percent_avg") or pre_baseline.get("idle_cpu_percent_avg") or 0)
    sc_slope = (cpu_analysis.get("cpu_net_increment_per_device") or {}).get("screencap")
    host_logical = int(host.get("cpu_count_logical") or 8)

    lite = _find_exp_id(experiments, "E1-1")
    rpa_cpu_4 = None
    if lite and not lite.get("skipped"):
        rpa_cpu_4 = (lite.get("host_during") or {}).get("cpu_percent_peak")

    mumu_plans = _build_device_memory_plan_1_to_10(
        matrix=matrix,
        experiments=experiments,
        pre_baseline=pre_baseline,
        limits=limits,
        per_mumu_gb=float(per_mumu or pre_baseline.get("per_mumu_idle_memory_gb") or 1.6),
        matched_devices=matched,
        include_ocr=False,
    )
    mumu_plan_by_n = {r["device_count"]: r for r in mumu_plans}

    out: List[Dict[str, Any]] = []
    for scheme in _scheme_defs():
        sid = scheme["scheme_id"]
        is_mumu = scheme.get("per_device_gb_source") == "measured_mumu_idle"
        exp_rows: List[Dict[str, Any]] = []
        if is_mumu:
            exp_rows = _experiment_rows_for_mumu(
                experiments=experiments,
                matrix=matrix,
                scheme_id=sid,
                scheme_rows=scheme_rows,
            )
        else:
            exp_rows = [
                {
                    "workload": "—",
                    "concurrency": "—",
                    "cpu_peak_pct": "—",
                    "cpu_avg_pct": "—",
                    "memory_peak_gb": "—",
                    "memory_delta_gb": "—",
                    "source": f"{scheme.get('experiment_phase')} — 尚无本机 benchmark 数据",
                }
            ]

        cap_rows = [
            _capacity_row_for_scheme_n(
                n,
                scheme=scheme,
                pre_baseline=pre_baseline,
                limits=limits,
                per_mumu_measured=float(per_mumu) if per_mumu else None,
                idle_cpu_avg=idle_cpu,
                sc_slope=float(sc_slope) if sc_slope else None,
                rpa_cpu_at_4=float(rpa_cpu_4) if rpa_cpu_4 else None,
                matched_devices=matched,
                mumu_load_plan=mumu_plan_by_n.get(n),
                host_logical_cpu=host_logical,
            )
            for n in range(1, 11)
        ]

        tier_label = {
            "measured": "本机实测",
            "measured_partial": "部分实测",
            "reference_only": "架构参考（待实测）",
        }.get(scheme.get("data_tier", ""), "—")

        exp_status = scheme.get("experiment_status", "pending")
        if is_mumu and exp_rows and any(r.get("source", "").endswith("实测") for r in exp_rows):
            exp_status = "partial" if scheme.get("data_tier") != "measured" else "partial"
            if scheme.get("scheme_id") == "S2_mumu_worker" and scheme_rows:
                exp_status = "partial"

        conditions = _build_experiment_conditions(
            scheme,
            host=host,
            pre_baseline=pre_baseline,
            matched_devices=matched,
            is_mumu=is_mumu,
        )
        evaluation = _default_evaluation({**scheme, "experiment_status": exp_status})

        scheme_out = {
            "scheme_id": sid,
            "title_zh": scheme["title_zh"],
            "components_zh": scheme["components_zh"],
            "host_layer": scheme.get("host_layer"),
            "device_layer": scheme.get("device_layer"),
            "orchestration_layer": scheme.get("orchestration_layer"),
            "data_tier": scheme.get("data_tier"),
            "data_tier_label_zh": tier_label,
            "experiment_phase": scheme.get("experiment_phase"),
            "experiment_status": exp_status,
            "prerequisites_zh": scheme.get("prerequisites_zh") or [],
            "hypothesis_zh": scheme.get("hypothesis_zh", ""),
            "experiment_conditions": conditions,
            "experiment_measurements": exp_rows,
            "capacity_1_to_10": cap_rows,
            "evaluation": evaluation,
        }
        out.append(scheme_out)

    comparison_matrix = _build_comparison_matrix(out)
    conclusion = _build_conclusion(out)

    return {
        "held_constant": _build_held_constant(report, cfg),
        "variable_matrix": _build_variable_matrix(out),
        "comparison_criteria": COMPARISON_CRITERIA,
        "comparison_matrix": comparison_matrix,
        "conclusion": conclusion,
        "schemes": out,
    }
