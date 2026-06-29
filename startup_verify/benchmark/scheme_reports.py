# -*- coding: utf-8 -*-
"""按控制变量法生成各方案：实验条件 + CPU/内存 + 1～10 容量 + 优缺点模板。"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Dict, List, Optional

from startup_verify.benchmark.config import BenchmarkConfig, scale_fold_count

# 全方案统一的固定 workload（控制变量 — 不变）
STANDARD_WORKLOADS = [
    {"id": "screencap", "label_zh": "ADB 截屏", "concurrency_levels": [1, 2, 4]},
    {"id": "rpa_lite", "label_zh": "精简 RPA（搜索并打开游戏）", "concurrency_levels": ["全设备并行"]},
]

# 横向对比评分维度（实验后人工/半自动填分，1～5）
COMPARISON_CRITERIA = [
    {"id": "resource_efficiency", "label_zh": "资源效率", "desc_zh": "同等设备数下 CPU/内存占用更低"},
    {"id": "deploy_simplicity", "label_zh": "部署简易度", "desc_zh": "Windows 本机可落地、依赖少、排错容易"},
    {"id": "scale_1_to_10", "label_zh": "规模扩展", "desc_zh": "1～10 台设备线性扩容能力与上限"},
    {"id": "rpa_performance", "label_zh": "RPA 性能", "desc_zh": "流程成功率与资源占用"},
    {"id": "stability", "label_zh": "稳定性", "desc_zh": "长稳运行、重启/崩溃频率"},
    {"id": "ops_cost", "label_zh": "运维成本", "desc_zh": "许可、云租、人力运维综合 TCO"},
]


def _find_exp_id(experiments: List[Dict[str, Any]], exp_id: str) -> Optional[Dict[str, Any]]:
    for item in experiments:
        if item.get("id") == exp_id:
            return item
    return None


def _normalize_report_scheme_id(raw: Any) -> str:
    key = str(raw or "S1").strip().upper()
    aliases = {
        "S1": "S1_mumu_appium",
        "S2": "S2_mumu_worker",
        "S3": "S3_mumu_full_docker",
        "S4": "S4_google_avd",
        "S5": "S5_wsl2_redroid",
        "S6": "S6_wsl2_waydroid",
        "S7": "S7_linux_redroid",
        "S8": "S8_linux_waydroid",
        "S9": "S9_aliyun_cloud",
        "S10": "S10_wetest_cloud",
    }
    return aliases.get(key, str(raw or "S1_mumu_appium"))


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
                "开启目标数量 MuMu，adb connect；**关闭** Google AVD / Redroid / Waydroid / 其他模拟器",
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
            "data_tier": "reference_only",
            "experiment_phase": "E0/E1/E2",
            "experiment_status": "pending",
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
            "data_tier": "reference_only",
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
            "scheme_id": "S4_google_avd",
            "title_zh": "Windows + Google AVD（官方 Android Emulator）+ Appium",
            "components_zh": "Win · Android SDK Emulator · AVD×N · Appium:4723 · 无 Docker",
            "host_layer": "Windows",
            "device_layer": "Google AVD（Android Emulator）",
            "orchestration_layer": "宿主机 Appium",
            "data_tier": "reference_only",
            "experiment_phase": "E3-google-avd",
            "experiment_status": "pending",
            "include_appium": True,
            "include_worker": False,
            "include_wsl_overhead_gb": 0.0,
            "extra_infra_gb": 0.5,
            "per_device_gb": 2.0,
            "per_device_gb_source": "AVD 默认 RAM 约 2GB/实例_架构参考(非本机实测)",
            "cpu_inference": "reference_avd_25pct_per_instance",
            "cpu_slope_pct_per_device": 25.0,
            "prerequisites_zh": [
                "**关闭 MuMu / Redroid / Waydroid** 等其它 Android 运行时",
                "安装 Android SDK：`platform-tools` + `emulator` + 系统镜像（可运行 `setup_appium_env_win.bat`）",
                "BIOS/Windows 启用虚拟化；Windows 上启用 **WHPX**（或 Hyper-V 下的加速器）",
                "创建 AVD：`avdmanager create avd`；多实例用不同端口启动：`emulator -avd <name> -port 5554`",
                "adb devices 可见 `emulator-5554` 等；`verify_config.json` 改为 emulator 设备 ID",
                "宿主机 Appium 4723；**不启动** Docker Worker",
            ],
            "hypothesis_zh": "官方模拟器兼容性好、无商业许可；多开内存/CPU 开销通常高于 MuMu，待实测对比",
        },
        {
            "scheme_id": "S5_wsl2_redroid",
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
            "scheme_id": "S6_wsl2_waydroid",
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
            "scheme_id": "S7_linux_redroid",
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
            "scheme_id": "S8_linux_waydroid",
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
            "scheme_id": "S9_aliyun_cloud",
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
            "scheme_id": "S10_wetest_cloud",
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
    pre_baseline: Dict[str, Any],
) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    idle_cpu_peak = float(
        pre_baseline.get("idle_cpu_percent_peak")
        or pre_baseline.get("idle_cpu_percent_avg")
        or 0
    )
    idle_mem_peak = float(
        pre_baseline.get("idle_memory_used_gb_peak")
        or pre_baseline.get("idle_memory_used_gb_avg")
        or 0
    )
    for row in matrix:
        cpu_peak = row.get("cpu_percent_peak")
        mem_peak = row.get("memory_used_gb_peak")
        rows.append(
            {
                "workload": row.get("workload"),
                "concurrency": row.get("concurrency"),
                "cpu_peak_pct": cpu_peak,
                "cpu_increment_peak_pct": (
                    row.get("cpu_increment_vs_idle_peak")
                    if row.get("cpu_increment_vs_idle_peak") is not None
                    else (
                        round(float(cpu_peak) - idle_cpu_peak, 1)
                        if isinstance(cpu_peak, (int, float))
                        else None
                    )
                ),
                "memory_peak_gb": mem_peak,
                "memory_increment_gb": (
                    row.get("memory_increment_gb")
                    if row.get("memory_increment_gb") is not None
                    else (
                        round(float(mem_peak) - idle_mem_peak, 3)
                        if isinstance(mem_peak, (int, float))
                        else None
                    )
                ),
                "latency_p95_ms": row.get("latency_p95_ms"),
                "source": "E1 实测",
            }
        )
    lite = _find_exp_id(experiments, "E1-1")
    if lite and not lite.get("skipped"):
        during = lite.get("host_during") or {}
        cpu_peak = during.get("cpu_percent_peak")
        mem_peak = during.get("memory_used_gb_peak")
        rows.append(
            {
                "workload": "rpa_lite",
                "concurrency": lite.get("device_count"),
                "cpu_peak_pct": cpu_peak,
                "cpu_increment_peak_pct": (
                    round(float(cpu_peak) - idle_cpu_peak, 1) if isinstance(cpu_peak, (int, float)) else None
                ),
                "memory_peak_gb": mem_peak,
                "memory_increment_gb": (
                    round(float(mem_peak) - idle_mem_peak, 3) if isinstance(mem_peak, (int, float)) else None
                ),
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


def _experiment_rows_from_vs_desktop(vs_desktop: Dict[str, Any]) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    for item in vs_desktop.get("workloads") or []:
        gross = item.get("host_total") or {}
        inc = item.get("increment_vs_desktop_net") or {}
        wl = str(item.get("workload") or "")
        if wl in ("screencap_ocr",):
            continue
        if wl == "rpa_lite_open_tongcheng":
            wl = "rpa_lite"
        lat = item.get("latency_p95_ms")
        wall = item.get("wall_sec")
        rows.append(
            {
                "workload": wl,
                "concurrency": item.get("concurrency"),
                "cpu_peak_pct": gross.get("cpu_percent_peak"),
                "cpu_avg_pct": gross.get("cpu_percent_avg"),
                "memory_peak_gb": gross.get("memory_used_gb_peak"),
                "memory_avg_gb": gross.get("memory_used_gb_avg"),
                "net_cpu_increment_peak_pct": inc.get("cpu_percent_peak"),
                "net_cpu_increment_avg_pct": inc.get("cpu_percent_avg"),
                "net_memory_increment_peak_gb": inc.get("memory_used_gb_peak"),
                "net_memory_increment_avg_gb": inc.get("memory_used_gb_avg"),
                "latency_p95_ms": lat,
                "wall_sec": wall,
                "source": "E1 实测",
                "data_basis": "vs_desktop_net",
            }
        )
    return rows


def _build_experiment_conditions(
    scheme: Dict[str, Any],
    *,
    host: Dict[str, Any],
    pre_baseline: Dict[str, Any],
    matched_devices: int,
    is_mumu: bool,
    vs_desktop: Dict[str, Any] | None = None,
) -> Dict[str, Any]:
    """每方案独立的实验条件（控制变量法中「该轮次的变量状态」）。"""
    if is_mumu and matched_devices > 0 and vs_desktop and vs_desktop.get("desktop_baseline_net"):
        desktop_net = vs_desktop.get("desktop_baseline_net") or {}
        scheme_online = vs_desktop.get("scheme_online_idle") or {}
        inc = scheme_online.get("increment_vs_desktop_net") or {}
        mem_peak = inc.get("memory_used_gb_peak")
        mem_avg = inc.get("memory_used_gb_avg")
        return {
            "recorded": True,
            "host_hardware_zh": (
                f"{host.get('platform', 'Windows')} · "
                f"{host.get('cpu_count_logical', '?')} 逻辑核 · "
                f"总内存 {host.get('memory_total_gb', '?')} GB"
            ),
            "device_layer_state_zh": f"MuMu ×{matched_devices} 在线（本轮实测）",
            "other_android_runtime_zh": "应关闭 Google AVD / Redroid / Waydroid / 其他模拟器（本轮仅 MuMu）",
            "desktop_baseline_net_zh": (
                f"初始 · CPU 峰/均 {desktop_net.get('cpu_percent_peak', '—')}% / "
                f"{desktop_net.get('cpu_percent_avg', '—')}% · 内存 峰/均 "
                f"{desktop_net.get('memory_used_gb_peak', '—')} / {desktop_net.get('memory_used_gb_avg', '—')} GB"
            ),
            "scheme_increment_vs_desktop_zh": (
                f"启动 {matched_devices} 台 · 相对初始净增 CPU 峰/均 +{inc.get('cpu_percent_peak', '—')}% / "
                f"+{inc.get('cpu_percent_avg', '—')}% · 内存 峰/均 +{mem_peak} / +{mem_avg} GB"
            ),
            "idle_baseline_zh": (
                f"（参考）压测前 20s：CPU 均值 {pre_baseline.get('idle_cpu_percent_avg', '—')}% · "
                f"内存 {pre_baseline.get('idle_memory_used_gb_avg', '—')} GB — 仅用于 workload 内对比"
            ),
            "per_device_idle_gb": (
                round(float(mem_peak) / matched_devices, 2)
                if isinstance(mem_peak, (int, float)) and matched_devices > 0
                else pre_baseline.get("per_mumu_idle_memory_gb")
            ),
            "measured_device_count": matched_devices,
            "note_zh": (
                "主口径：初始 = `host_baseline_desktop.json`（未开实验服务，扣 Cursor+钉钉）；"
                "净增 = 启动 N 台 MuMu 相对初始的增量，非压测前 MuMu 已开快照"
            ),
        }
    if is_mumu and matched_devices > 0 and pre_baseline:
        return {
            "recorded": True,
            "host_hardware_zh": (
                f"{host.get('platform', 'Windows')} · "
                f"{host.get('cpu_count_logical', '?')} 逻辑核 · "
                f"总内存 {host.get('memory_total_gb', '?')} GB"
            ),
            "device_layer_state_zh": f"MuMu ×{matched_devices} 在线（本轮实测）",
            "other_android_runtime_zh": "应关闭 Google AVD / Redroid / Waydroid / 其他模拟器（本轮仅 MuMu）",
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
    from startup_verify.benchmark.desktop_baseline import host_cpu_physical_cores

    host = report.get("host") or {}
    limits = dict((cfg.raw.get("device_scale_lab") or {}))
    lab_formula = str(limits.get("capacity_formula_zh") or "")
    cpu_physical = host_cpu_physical_cores(cfg.raw)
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
            "cpu_physical": cpu_physical,
            "memory_total_gb": host.get("memory_total_gb"),
            "note_zh": (
                f"CPU 换算固定 **{cpu_physical} 物理核**；"
                "初始基线全员引用 `host_baseline_desktop.json`（一次采集，不随轮次重采）"
            ),
        },
        "workloads_zh": workloads,
        "device_count_range": "N = 1～10 台移动设备",
        "scale_repeats_zh": (
            f"每个 N 须完成 F1～F{scale_fold_count(cfg.raw)} 五次压测"
            f"（`report_*_n*_f*_*.json`），净增/建议取有效次数算术平均"
        ),
        "capacity_formula_zh": lab_formula,
        "isolation_zh": (
            "对照基线：`host_baseline_desktop.json`（Windows 未启动方案，扣 Cursor+钉钉）；"
            f"每方案每个 N 独立压测 F1～F{scale_fold_count(cfg.raw)} → 启动 N 台 + 本方案编排 → 标准 workload"
        ),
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


def _increment_from_report_json(data: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    vs = (data.get("summary") or {}).get("vs_desktop_baseline")
    if not isinstance(vs, dict):
        vs = (data.get("resource_analysis") or {}).get("vs_desktop_baseline")
    if not isinstance(vs, dict):
        return None
    baseline_net = vs.get("desktop_baseline_net") or {}
    online = vs.get("scheme_online_idle") or {}
    observed_net = online.get("host_net_of_cursor_dingtalk") or {}
    if baseline_net.get("memory_used_gb_peak") is not None and observed_net.get("memory_used_gb_peak") is not None:
        from startup_verify.benchmark.desktop_baseline import increment_net

        return increment_net(observed_net, baseline_net)
    return None


def _scale_increment_dict(inc: Dict[str, Any], from_n: int, to_n: int) -> Dict[str, Any]:
    if from_n <= 0 or to_n <= 0:
        return dict(inc)
    ratio = to_n / from_n
    out: Dict[str, Any] = {}
    for key, ndigits in (
        ("memory_used_gb_peak", 3),
        ("memory_used_gb_avg", 3),
        ("cpu_percent_peak", 2),
        ("cpu_percent_avg", 2),
    ):
        val = inc.get(key)
        if isinstance(val, (int, float)):
            out[key] = round(float(val) * ratio, ndigits)
    return out


def _matched_device_count_from_report(data: Dict[str, Any]) -> int:
    matched = int((data.get("summary") or {}).get("matched_device_count") or 0)
    if matched:
        return matched
    for exp in data.get("experiments") or []:
        if exp.get("id") == "E0-1b":
            matched = int(exp.get("matched_count") or 0)
            if matched:
                return matched
        if exp.get("id") == "E1-1" and not exp.get("skipped"):
            dc = int(exp.get("device_count") or exp.get("success_count") or 0)
            if dc:
                return dc
    scale = data.get("scale_round") or {}
    online = int(scale.get("adb_online_count") or 0)
    if online:
        return online
    vs = (data.get("summary") or {}).get("vs_desktop_baseline")
    if not isinstance(vs, dict):
        vs = (data.get("resource_analysis") or {}).get("vs_desktop_baseline")
    if isinstance(vs, dict):
        dc = vs.get("scheme_device_count")
        if isinstance(dc, int) and dc > 0:
            return dc
    return 0


def _scale_round_valid_for_n(data: Dict[str, Any], n: int) -> bool:
    """文件名 n 必须与 scale 轮次期望台数、实际 matched 一致，且无缺台。"""
    scale = data.get("scale_round") or {}
    expected = int(scale.get("expected_device_count") or 0)
    if expected != n:
        return False
    if scale.get("count_mismatch"):
        return False
    return _matched_device_count_from_report(data) == n


def _parse_scale_report_filename(name: str) -> Optional[Dict[str, Any]]:
    pattern = re.compile(
        r"^report_(?P<prefix>s\d+)_n(?P<n>\d+)(?:_f(?P<fold>\d+))?_(?P<stamp>\d{8}_\d{6})\.json$",
        re.I,
    )
    m = pattern.match(name)
    if not m:
        return None
    fold_raw = m.group("fold")
    return {
        "prefix": m.group("prefix").lower(),
        "n": int(m.group("n")),
        "fold": int(fold_raw) if fold_raw else None,
        "stamp": m.group("stamp"),
    }


def _average_increment_dicts(items: List[Dict[str, Any]]) -> Dict[str, Any]:
    if not items:
        return {}
    out: Dict[str, Any] = {}
    for key, ndigits in (
        ("memory_used_gb_peak", 3),
        ("memory_used_gb_avg", 3),
        ("cpu_percent_peak", 2),
        ("cpu_percent_avg", 2),
    ):
        vals = [float(x[key]) for x in items if isinstance(x.get(key), (int, float))]
        if vals:
            out[key] = round(sum(vals) / len(vals), ndigits)
    return out


def _increment_dict_without_meta(inc: Dict[str, Any]) -> Dict[str, Any]:
    return {k: v for k, v in inc.items() if not str(k).startswith("_")}


def _discover_scale_measured_increments(
    output_dir: Path,
    scheme_id: str,
    *,
    fold_total: int = 5,
) -> Dict[int, Dict[str, Any]]:
    """合并同方案各 scale-n 的净增：每个 N 对 F1～F5 取算术平均（每 fold 取最新 JSON）。"""
    sid = _normalize_report_scheme_id(scheme_id)
    prefix = sid.split("_")[0].lower()
    best: Dict[tuple[int, int], tuple[str, Dict[str, Any], str]] = {}
    legacy_best: Dict[int, tuple[str, Dict[str, Any], str]] = {}
    if not output_dir.is_dir():
        return {}
    for path in output_dir.glob(f"report_{prefix}_n*.json"):
        parsed = _parse_scale_report_filename(path.name)
        if not parsed or parsed["prefix"] != prefix:
            continue
        n = parsed["n"]
        fold = parsed["fold"]
        stamp = parsed["stamp"]
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        round_scheme = _normalize_report_scheme_id((data.get("scale_round") or {}).get("scheme_id"))
        if round_scheme != sid:
            continue
        if not _scale_round_valid_for_n(data, n):
            continue
        inc = _increment_from_report_json(data)
        if not inc:
            continue
        scale = data.get("scale_round") or {}
        json_fold = scale.get("fold")
        if fold is None:
            if isinstance(json_fold, int) and json_fold > 0:
                fold = int(json_fold)
            else:
                prev = legacy_best.get(n)
                if prev is None or stamp > prev[0]:
                    legacy_best[n] = (stamp, inc, path.name)
                continue
        if fold < 1 or fold > fold_total:
            continue
        key = (n, fold)
        prev = best.get(key)
        if prev is None or stamp > prev[0]:
            best[key] = (stamp, inc, path.name)
    for n, (stamp, inc, name) in legacy_best.items():
        if (n, 1) not in best:
            best[(n, 1)] = (stamp, inc, name)
    result: Dict[int, Dict[str, Any]] = {}
    for n in range(1, 11):
        folds_present = sorted(f for (nn, f) in best if nn == n)
        if not folds_present:
            continue
        incs = [best[(n, f)][1] for f in folds_present]
        avg = _average_increment_dicts(incs)
        result[n] = {
            **avg,
            "_fold_count": len(folds_present),
            "_fold_total": fold_total,
            "_folds": folds_present,
            "_fold_reports": {str(f): best[(n, f)][2] for f in folds_present},
        }
    return result


def _row_increment_for_n(
    n: int,
    measured_by_n: Dict[int, Dict[str, Any]],
) -> tuple[Optional[Dict[str, Any]], bool, bool]:
    """返回 (净增字典, 是否有≥1次 fold 实测, 是否已完成全部 fold)。"""
    if n in measured_by_n:
        raw = measured_by_n[n]
        inc = _increment_dict_without_meta(raw)
        fold_count = int(raw.get("_fold_count") or 0)
        fold_total = int(raw.get("_fold_total") or 5)
        return inc, fold_count > 0, fold_count >= fold_total and fold_count > 0
    if not measured_by_n:
        return None, False, False
    max_n = max(measured_by_n)
    if n > max_n:
        anchor = _increment_dict_without_meta(measured_by_n[max_n])
        return _scale_increment_dict(anchor, max_n, n), False, False
    return None, False, False


def _increment_peak_scaled(
    n: int,
    matched_devices: int,
    increment: Dict[str, Any],
    *,
    key: str,
) -> Optional[float]:
    if matched_devices <= 0:
        return None
    raw = increment.get(key)
    if not isinstance(raw, (int, float)):
        return None
    return round(float(raw) * n / matched_devices, 3)


def _recommended_from_initial_plus_increment(
    *,
    desktop_net: Dict[str, Any],
    online_inc: Dict[str, Any],
    n: int,
    matched_devices: int,
    host_physical_cpu: int,
) -> tuple[Optional[float], Optional[float]]:
    """建议 = 初始峰值 + 净增峰值（与报告表内列同口径）。"""
    init_mem = desktop_net.get("memory_used_gb_peak")
    inc_mem = _increment_peak_scaled(n, matched_devices, online_inc, key="memory_used_gb_peak")
    rec_mem: Optional[float] = None
    if isinstance(init_mem, (int, float)) and inc_mem is not None:
        rec_mem = round(float(init_mem) + inc_mem, 1)

    init_cpu_pct = desktop_net.get("cpu_percent_peak")
    inc_cpu_pct = _increment_peak_scaled(n, matched_devices, online_inc, key="cpu_percent_peak")
    rec_cpu: Optional[float] = None
    if isinstance(init_cpu_pct, (int, float)) and inc_cpu_pct is not None:
        init_cores = round(float(init_cpu_pct) / 100.0 * host_physical_cpu, 1)
        inc_cores = round(float(inc_cpu_pct) / 100.0 * host_physical_cpu, 1)
        rec_cpu = round(init_cores + inc_cores, 1)
    return rec_mem, rec_cpu


def _capacity_row_for_scheme_n(
    n: int,
    *,
    host_physical_cpu: int,
    desktop_baseline_net: Optional[Dict[str, Any]] = None,
    row_increment: Optional[Dict[str, Any]] = None,
    is_row_measured: bool = False,
    is_row_fully_measured: bool = False,
    fold_count: int = 0,
    fold_total: int = 5,
    folds: Optional[List[int]] = None,
) -> Dict[str, Any]:
    """容量行：仅「初始峰 + 净增峰」；无实测/外推净增时建议填 —。"""
    desktop_net = desktop_baseline_net or {}
    rec_mem: Optional[float] = None
    rec_cpu_cores: Optional[float] = None
    cpu_src = "—"
    if row_increment and desktop_net.get("memory_used_gb_peak") is not None:
        rec_mem, rec_cpu_cores = _recommended_from_initial_plus_increment(
            desktop_net=desktop_net,
            online_inc=row_increment,
            n=n,
            matched_devices=n,
            host_physical_cpu=host_physical_cpu,
        )
        cpu_src = "初始峰 + 净增峰" if is_row_measured else "初始峰 + 净增峰（按已测最大 N 外推）"

    return {
        "device_count": n,
        "recommended_memory_gb": rec_mem,
        "recommended_cpu_cores": rec_cpu_cores,
        "cpu_data_source": cpu_src,
        "is_row_measured": is_row_measured,
        "is_row_fully_measured": is_row_fully_measured,
        "fold_count": fold_count,
        "fold_total": fold_total,
        "folds": folds or [],
        "row_increment": row_increment,
    }


def build_scheme_reports(
    report: Dict[str, Any],
    cfg: BenchmarkConfig,
    *,
    capacity: Dict[str, Any],
    matrix: List[Dict[str, Any]],
    scheme_rows: List[Dict[str, Any]],
    vs_desktop: Dict[str, Any] | None = None,
) -> List[Dict[str, Any]]:
    experiments = report.get("experiments") or []
    pre_baseline = capacity.get("pre_experiment_baseline") or {}
    host = report.get("host") or {}

    from startup_verify.benchmark.desktop_baseline import (
        desktop_baseline_net,
        host_cpu_physical_cores,
        load_desktop_baseline,
    )

    matched = int((report.get("summary") or {}).get("matched_device_count") or 0)
    if not matched:
        for exp in experiments:
            if exp.get("id") == "E0-1b":
                matched = int(exp.get("matched_count") or 0)

    scale_round = report.get("scale_round") or {}
    report_scheme_id = _normalize_report_scheme_id(scale_round.get("scheme_id"))

    baseline_net: Dict[str, Any] = {}
    try:
        baseline_net = desktop_baseline_net(load_desktop_baseline())
    except FileNotFoundError:
        baseline_net = dict((vs_desktop or {}).get("desktop_baseline_net") or {})

    host_physical = host_cpu_physical_cores(cfg.raw)
    fold_total = scale_fold_count(cfg.raw)

    measured_by_n_all = _discover_scale_measured_increments(
        cfg.output_dir,
        report_scheme_id,
        fold_total=fold_total,
    )
    max_measured_n_all = max(measured_by_n_all) if measured_by_n_all else 0

    out: List[Dict[str, Any]] = []
    for scheme in _scheme_defs():
        sid = scheme["scheme_id"]
        is_mumu = scheme.get("per_device_gb_source") == "measured_mumu_idle"
        measured_by_n = measured_by_n_all if sid == report_scheme_id and is_mumu else {}
        max_measured_n = max(measured_by_n) if measured_by_n else 0
        scheme_measured = bool(measured_by_n) or (sid == report_scheme_id and matched > 0 and bool(vs_desktop))
        scheme_vs_desktop = vs_desktop if sid == report_scheme_id and matched > 0 and bool(vs_desktop) else None
        exp_rows: List[Dict[str, Any]] = []
        if is_mumu:
            if scheme_vs_desktop and scheme_vs_desktop.get("workloads"):
                exp_rows = _experiment_rows_from_vs_desktop(scheme_vs_desktop)
            elif scheme_measured:
                exp_rows = _experiment_rows_for_mumu(
                    experiments=experiments,
                    matrix=matrix,
                    scheme_id=sid,
                    scheme_rows=scheme_rows,
                    pre_baseline=pre_baseline,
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
                        "source": "待本方案独立开一轮（不得复用其它方案实测）",
                    }
                ]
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

        cap_rows = []
        for n in range(1, 11):
            raw_row = measured_by_n.get(n) if measured_by_n else None
            row_inc, is_row_measured, is_row_fully_measured = _row_increment_for_n(n, measured_by_n)
            cap_rows.append(
                _capacity_row_for_scheme_n(
                    n,
                    host_physical_cpu=host_physical,
                    desktop_baseline_net=baseline_net if row_inc else None,
                    row_increment=row_inc,
                    is_row_measured=is_row_measured,
                    is_row_fully_measured=is_row_fully_measured,
                    fold_count=int((raw_row or {}).get("_fold_count") or 0),
                    fold_total=int((raw_row or {}).get("_fold_total") or fold_total),
                    folds=list((raw_row or {}).get("_folds") or []),
                )
            )

        if measured_by_n:
            tier_label = "部分实测"
            exp_status = "partial"
        elif scheme_measured:
            tier_label = "部分实测" if scheme.get("data_tier") == "measured_partial" else "本机实测"
            exp_status = "partial"
        elif scheme.get("data_tier") == "reference_only":
            tier_label = "架构参考（待实测）"
            exp_status = "pending"
        else:
            tier_label = {
                "measured": "本机实测",
                "measured_partial": "部分实测",
                "reference_only": "架构参考（待实测）",
            }.get(scheme.get("data_tier", ""), "—")
            exp_status = scheme.get("experiment_status", "pending")

        conditions = _build_experiment_conditions(
            scheme,
            host=host,
            pre_baseline=pre_baseline,
            matched_devices=max(measured_by_n) if measured_by_n else (matched if scheme_measured else 0),
            is_mumu=is_mumu,
            vs_desktop=scheme_vs_desktop,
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
            "capacity_measured": scheme_measured,
            "measured_increments_by_n": {
                str(k): {
                    **_increment_dict_without_meta(v),
                    "fold_count": v.get("_fold_count"),
                    "fold_total": v.get("_fold_total"),
                    "folds": v.get("_folds"),
                    "fold_reports": v.get("_fold_reports"),
                }
                for k, v in measured_by_n.items()
            },
            "max_measured_n": max_measured_n,
            "report_scheme_id": report_scheme_id,
            "desktop_baseline_net": baseline_net,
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
