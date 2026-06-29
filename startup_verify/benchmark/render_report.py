# -*- coding: utf-8 -*-
"""
从 benchmark JSON 生成《容器承载与移动设备量级性能调研》技术方案报告（Markdown）。

用法:
  python -m startup_verify.benchmark.render_report
  python -m startup_verify.benchmark.render_report tests/device_scale_lab/report_all_*.json
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

from startup_verify.benchmark.architecture_catalog import build_architecture_landscape

_MODULE_DIR = Path(__file__).resolve().parent.parent
_REPO_ROOT = _MODULE_DIR.parent
_DEFAULT_JSON = _REPO_ROOT / "tests" / "device_scale_lab" / "latest_report.json"
_DEFAULT_OUT = _REPO_ROOT / "tests" / "device_scale_lab" / "技术方案报告.md"


def _fmt_latency(ms: Any) -> str:
    if not isinstance(ms, (int, float)):
        return "待测"
    if float(ms) >= 1000:
        return f"~{round(float(ms) / 1000, 1)}s ({ms} ms)"
    return f"{ms} ms"


def _find_exp(experiments: List[Dict[str, Any]], exp_id: str) -> Optional[Dict[str, Any]]:
    for item in experiments:
        if item.get("id") == exp_id:
            return item
    return None


def _levels_table(
    exp: Optional[Dict[str, Any]],
    *,
    value_key: str = "p95_ms",
    include_cpu_avg: bool = False,
) -> List[str]:
    if not exp or exp.get("skipped"):
        return ["| — | 实验跳过或未执行 | — | — | — | — |"]
    rows: List[str] = []
    for lv in exp.get("levels") or []:
        lat = (lv.get("latency_ms") or {}).get(value_key)
        during = lv.get("host_during") or {}
        delta = lv.get("host_delta") or {}
        cost = lv.get("resource_cost") or {}
        cpu_peak = during.get("cpu_percent_peak") or cost.get("cpu_percent_peak_during") or "—"
        cpu_avg = during.get("cpu_percent_avg") or "—"
        mem = during.get("memory_used_gb_peak") or cost.get("memory_used_gb_peak_during") or "—"
        mem_d = delta.get("memory_used_gb_delta")
        if include_cpu_avg:
            rows.append(
                f"| {lv.get('concurrency')} | {lat if lat is not None else '—'} | {cpu_peak} | {cpu_avg} | {mem} | {mem_d if mem_d is not None else '—'} |"
            )
        else:
            rows.append(
                f"| {lv.get('concurrency')} | {lat if lat is not None else '—'} | {cpu_peak} | {mem} | {mem_d if mem_d is not None else '—'} |"
            )
    return rows or ["| — | 无数据 | — | — | — | — |"]


def _cpu_matrix_rows(matrix: List[Dict[str, Any]]) -> str:
    if not matrix:
        return "| — | — | — | — | — | — | — |"
    lines = []
    for r in matrix:
        net = (r.get("net_resource_cost") or {}).get("cpu_net") or {}
        lines.append(
            f"| {r.get('workload')} | {r.get('concurrency')} | {r.get('cpu_percent_peak', '—')} | "
            f"{r.get('cpu_percent_avg', '—')} | {net.get('peak_net', '—')} | "
            f"{r.get('memory_used_gb_peak', '—')} | {r.get('memory_percent_peak', '—')} |"
        )
    return "\n".join(lines)


def _configuration_profiles_table(profiles: List[Dict[str, Any]]) -> str:
    if not profiles:
        return "| — | 需重跑实验生成 configuration_profiles | — | — | — | — | — |"
    lines = []
    for p in profiles:
        machines = int(p.get("machine_count") or 1)
        fleet = p.get("total_stable_mumu_fleet", p.get("stable_mumu_instances"))
        lines.append(
            f"| {p.get('label_zh')} | {p.get('memory_total_gb')} GB / {p.get('cpu_logical')}C | "
            f"{p.get('stable_mumu_instances')} × {machines} = **{fleet}** | "
            f"{p.get('stable_screencap_concurrency')} | {p.get('stable_ocr_concurrency')} | "
            f"{p.get('stable_rpa_lite_parallel')} | {p.get('recommended_worker_replicas')} |"
        )
    return "\n".join(lines)


def _device_memory_plan_table(rows: List[Dict[str, Any]], *, show_poc: bool = False) -> str:
    if not rows:
        return "| — | 需 E1 实测 JSON | — | — | — | — | — |"
    lines = []
    for r in rows:
        flags = r.get("feasibility_flags") or []
        if r.get("verified_device_count_on_host"):
            note = "**本机 N 台待机实测**"
        elif "memory_need_upgrade" in flags:
            note = f"生产建议 {r.get('recommended_host_memory_gb')} GB > 本机总量"
        elif r.get("load_memory_increment_gb") is None:
            note = "负载增量未实测"
        else:
            note = "见 §5.3 实测"
        idle_rec = r.get("recommended_host_memory_gb_idle", "—")
        load_rec = r.get("recommended_host_memory_gb_under_load")
        rec = r.get("recommended_host_memory_gb", idle_rec)
        load_inc = r.get("load_memory_increment_gb")
        if show_poc:
            lines.append(
                f"| {r.get('device_count')} | {r.get('memory_idle_gb', '—')} | {idle_rec} | "
                f"{r.get('recommended_host_memory_gb_poc_lite', '—')} | "
                f"{r.get('recommended_host_memory_gb_poc_adb_only', '—')} | "
                f"{load_inc if load_inc is not None else '—'} | "
                f"{load_rec if load_rec is not None else '—'} | **{rec}** | {note} |"
            )
        else:
            lines.append(
                f"| {r.get('device_count')} | {r.get('memory_idle_gb', '—')} | {idle_rec} | "
                f"{load_inc if load_inc is not None else '—'} | "
                f"{load_rec if load_rec is not None else '—'} | **{rec}** | {note} |"
            )
    return "\n".join(lines)


def _measured_concurrency_table(rows: List[Dict[str, Any]], *, include_ocr: bool) -> str:
    if not rows:
        return "| — | 无 E1 并发实测 | — | — | — | — | — | — |"
    lines = []
    for r in rows:
        wl = r.get("workload")
        if wl == "screencap_ocr" and not include_ocr:
            continue
        lat = r.get("latency_p95_ms")
        wall = r.get("wall_sec")
        perf = f"{wall}s" if wall is not None else (_fmt_latency(lat) if lat is not None else "—")
        lines.append(
            f"| {wl} | {r.get('concurrency')} | {r.get('mumu_instances_online')} | "
            f"{r.get('cpu_percent_peak', '—')} | {r.get('cpu_increment_vs_idle', '—')} | "
            f"{r.get('memory_used_gb_peak', '—')} | {r.get('memory_increment_gb', '—')} | {perf} | "
            f"{r.get('note_zh', '实测')} |"
        )
    return "\n".join(lines) if lines else "| — | 本 scope 无对应 workload | — | — | — | — | — | — | — |"


def _full_concurrent_table(rows: List[Dict[str, Any]], *, include_ocr: bool) -> str:
    """已废弃：转发至内存规划表（避免旧报告模板误用外推列）。"""
    del include_ocr
    return _device_memory_plan_table(rows)


def _fleet_1_to_10_table(rows: List[Dict[str, Any]], *, include_ocr: bool) -> str:
    """待机/负载内存规划（与 _device_memory_plan_table 相同）。"""
    del include_ocr
    return _device_memory_plan_table(rows)


def _scope_path_summary(scope: Dict[str, Any], summary: Dict[str, Any], rpa_lite: Dict[str, Any]) -> str:
    if not scope:
        return "| — | — | — | — | — |"
    sc_p95_4 = (summary.get("screencap_concurrency_p95_ms") or {}).get("4")
    ocr_p95_4 = (summary.get("ocr_concurrency_p95_ms") or {}).get("4")
    perf = f"截屏 c=4 p95 {_fmt_latency(sc_p95_4)}"
    if scope.get("include_ocr"):
        if scope.get("ocr_benchmark_executed"):
            perf += f"；OCR c=4 p95 {_fmt_latency(ocr_p95_4)}"
        else:
            perf += "；OCR 未实测"
    if rpa_lite.get("elapsed_ms"):
        perf += f"；RPA {rpa_lite.get('success_count')}/{rpa_lite.get('device_count')} @ {round(float(rpa_lite['elapsed_ms'])/1000, 1)}s"
    cpu_peak = scope.get("cpu_percent_peak_observed", "—")
    bottleneck = scope.get("primary_bottleneck", "—")
    n4 = next((r for r in (scope.get("device_memory_plan_1_to_10") or scope.get("fleet_capacity_1_to_10") or []) if r.get("device_count") == 4), {})
    rec4_idle = n4.get("recommended_host_memory_gb_idle", "—")
    rec4_load = n4.get("recommended_host_memory_gb_under_load", rec4_idle)
    return f"| **{scope.get('label_zh', '—')}** | {perf} | CPU 峰值 **{cpu_peak}%** | 4台建议主机 待机 **{rec4_idle} GB** / 负载 **{rec4_load} GB** | `{bottleneck}` |"


def _pre_baseline_section(pre: Dict[str, Any]) -> str:
    if not pre:
        return "无空闲基线数据（需含 `isolation.idle_during` 的完整实验 JSON）。"
    n = pre.get("measured_with_mumu_count", "?")
    per = pre.get("per_mumu_idle_memory_gb", "?")
    os_gb = pre.get("os_and_services_memory_gb", "?")
    return f"""| 项目 | 实验前占用（压测未开始） | 说明 |
|------|--------------------------|------|
| 采样条件 | {n} 台 MuMu 已在线 | 正式 E1 前的 20s 空闲基线 |
| **CPU 峰值** | **{pre.get('idle_cpu_percent_peak', '—')}%** | 容量规划基线（非均值） |
| **内存已用 峰值** | **{pre.get('idle_memory_used_gb_peak', '—')} GB** | 含模拟器待机占用 |
| CPU 均值（参考） | {pre.get('idle_cpu_percent_avg', '—')}% | 仅作背景噪声参考 |
| 内存已用 均值（参考） | {pre.get('idle_memory_used_gb_avg', '—')} GB | 仅作背景噪声参考 |
| OS+桌面 固定预留 | **{os_gb} GB** | 配置 `os_reserve_memory_gb` |
| 单台 MuMu 待机内存 | **{per} GB** | (空闲内存峰值 − OS预留) / {n}，可算时 |
| 单 Appium Server | **{pre.get('appium_server_memory_gb', '—')} GB** | 估算，计入总需求 |
| Docker Worker / 副本 | **{pre.get('docker_worker_memory_gb_per_replica', '—')} GB** | 估算，按设备数选副本 |

> {pre.get('method_zh', '')}"""


def _fleet_memory_breakdown_example(row: Optional[Dict[str, Any]]) -> str:
    if not row:
        return ""
    b = row.get("memory_breakdown_gb") or {}
    return (
        f"示例（{row.get('device_count')} 台）：OS {b.get('os_and_services')} GB + "
        f"MuMu {b.get('mumu_idle')} GB + Appium {b.get('appium')} GB + "
        f"Worker×{row.get('worker_replicas')} {b.get('docker_worker')} GB + "
        f"余量 {b.get('min_avail_reserve')} GB → 建议主机 **{row.get('recommended_host_memory_gb')} GB**"
    )


def _s1_capacity_formula_section() -> str:
    return """**统一口径（全员方案适用）**

| 步骤 | 说明 |
|------|------|
| 1. 初始基线 | 固定引用 `tests/device_scale_lab/host_baseline_desktop.json`（`collect_desktop_baseline.py` 一次采集；未开 MuMu/实验服务；**逐采样动态扣 Cursor+钉钉**） |
| 2. 规模重复 | 每个 **S×N** 须压测 **F1～F5 五次**（`report_*_n*_f*_*.json`）；表中净增/建议 = 有效次数**算术平均** |
| 3. 净增峰 | 方案在线内存峰 − 初始内存峰（扣 Cursor+钉钉） |
| 4. 净增均 | 方案在线内存均 − **初始内存峰**（与净增峰同锚点，保证净增峰 ≥ 净增均） |
| 5. CPU 换算 | **8 物理核** 固定；核数 = CPU% ÷ 100 × 8（保留 1 位小数） |
| 6. 建议 | **建议内存GB = 初始内存峰 + 净增内存峰**；**建议CPU核 = 初始CPU核(峰) + 净增CPU核(峰)** |

> 未独立实测的方案，净增/建议列填 **—**。N 大于已测最大台数时，仅允许按已测最大 N 的净增线性外推。来源列 **部分(k/5)** 表示 F1～F5 尚未跑满。"""


def _e1_lite_section(exp: Optional[Dict[str, Any]]) -> str:
    if not exp or exp.get("skipped"):
        return "未执行（`e1_execute_plan=false` 或设备离线）。"
    during = exp.get("host_during") or {}
    delta = exp.get("host_delta") or {}
    reports = exp.get("reports") or []
    dev_rows = "\n".join(
        f"| {r.get('label', r.get('device_id'))} | {r.get('device_id')} | {r.get('ok')} | {r.get('activity', '—')} |"
        for r in reports
    )
    return f"""| 指标 | 数值 |
|------|------|
| 流程 | `{exp.get('flow_note', 'benchmark_search_and_open_game')}` |
| 成功率 | **{exp.get('success_count')}/{exp.get('device_count')}** |
| 总耗时 | **{round(float(exp.get('elapsed_ms') or 0) / 1000, 1)} s** |
| CPU 峰值 / 均值 | **{during.get('cpu_percent_peak', '—')}%** / {during.get('cpu_percent_avg', '—')}% |
| 内存峰值占用率 | **{during.get('memory_percent_peak', '—')}%** |
| 内存增量 GB | {delta.get('memory_used_gb_delta', '—')} |

**各设备结果**

| 标签 | ADB | OK | 前台 Activity |
|------|-----|----|---------------|
{dev_rows}"""


def _container_scheme_comparison_table(rows: List[Dict[str, Any]]) -> str:
    if not rows:
        return "| — | E2 未执行或无 scheme_results | — | — | — | — | — | — | — |"
    lines = []
    for r in rows:
        vs = r.get("vs_host_baseline_mem_delta_gb")
        vs_s = f"{vs:+.3f}" if isinstance(vs, (int, float)) else "—"
        lines.append(
            f"| {r.get('label_zh', r.get('scheme_id'))} | {r.get('containers_zh', '—')} | "
            f"{r.get('probe_ok', '—')} | {r.get('deploy_ms', '—')} | "
            f"{r.get('adb_probe_ms', '—')} | {r.get('appium_probe_ms', '—')} | "
            f"{r.get('host_cpu_peak', '—')} | {r.get('host_mem_delta_gb', '—')} | "
            f"{r.get('docker_memory_gb', '—')} | {vs_s} |"
        )
    return "\n".join(lines)


def _docker_section(
    e2: Optional[Dict[str, Any]],
    container_scale: List[Dict[str, Any]],
    scheme_rows: List[Dict[str, Any]],
) -> str:
    if not e2:
        return "未纳入实验轮次。"
    if e2.get("skipped"):
        reason = e2.get("reason") or "未启用"
        lines = [
            f"**状态**: 跳过 — `{reason}`",
            "",
            "| 检查项 | 结果 |",
            "|--------|------|",
            f"| compose 文件 | `{e2.get('compose_file', '—')}` |",
            f"| ADB 目标 | `{e2.get('adb_target', '—')}` |",
            f"| 计划方案数 | {len(e2.get('schemes_planned') or [])} |",
        ]
        if e2.get("docker_daemon_ok") is False:
            lines.append("| Docker 守护进程 | **未运行** |")
            err = (e2.get("docker_daemon_error") or "")[:120]
            if err:
                lines.append(f"| 错误摘要 | `{err}` |")
        if e2.get("recommendation_zh"):
            lines.extend(["", f"**建议**: {e2.get('recommendation_zh')}"])
        lines.extend(
            [
                "",
                "**论证缺口**: 本机 Windows 各容器方案对比 **尚无实测**（需 Docker Desktop + MuMu + adb 就绪）。",
            ]
        )
        return "\n".join(lines)

    if scheme_rows:
        header = (
            "| 方案 | 容器组成 | 探针 OK | 部署 ms | ADB ms | Appium ms | "
            "宿主机 CPU 峰值 % | 宿主机内存增量 GB | 容器内存 GB | Δ相对 A0 |"
        )
        sep = "|---|---|:---:|:---:|:---:|:---:|:---:|:---:|:---:|:---:|"
        body = _container_scheme_comparison_table(scheme_rows).splitlines()
        note = e2.get("notes_zh") or ""
        conclusion = (
            "\n\n**解读**: Δ相对 A0 = 该方案宿主机内存增量 − 宿主机直连基线；"
            "**Android 始终在 MuMu 宿主机**，容器仅 Worker/Appium/Redis。"
            " Appium 容器映射宿主机 **4724→容器 4723**，避免与宿主机 Appium 4723 冲突。"
        )
        return "\n".join([f"> {note}", "", header, sep, *body]) + conclusion

    if not e2.get("scale_levels") and not container_scale:
        return "已启用但无 scheme_results / scale_levels 数据。"

    header = (
        "| Worker 副本 | 部署 OK | ADB 探针 OK | 宿主机 CPU 峰值 % | 宿主机内存增量 GB | "
        "容器内存 (docker stats) |"
    )
    sep = "|---|---|---|---|---|---|"
    body: List[str] = []
    levels = e2.get("scale_levels") or container_scale
    for lv in levels:
        stats = lv.get("docker_stats") or []
        mem_parts = []
        for st in stats:
            if isinstance(st, dict) and st.get("Name"):
                mem_parts.append(f"{st.get('Name')}: {st.get('MemUsage', '—')}")
        mem_str = "; ".join(mem_parts) if mem_parts else "—"
        body.append(
            f"| {lv.get('replicas') or lv.get('worker_replicas')} | {lv.get('deploy_ok', '—')} | "
            f"{lv.get('probe_ok', '—')} | "
            f"{(lv.get('host_during') or {}).get('cpu_percent_peak') or lv.get('cpu_percent_peak', '—')} | "
            f"{(lv.get('host_delta') or {}).get('memory_used_gb_delta') or lv.get('memory_used_gb_delta', '—')} | "
            f"{mem_str} |"
        )
    return "\n".join([header, sep, *body])


def _fmt_inc_pair(peak: Any, avg: Any, *, suffix: str = "") -> str:
    def _one(v: Any) -> str:
        if v is None or v == "None":
            return "—"
        if isinstance(v, (int, float)):
            sign = "+" if float(v) >= 0 else ""
            return f"{sign}{v}{suffix}"
        return str(v)

    return f"{_one(peak)} / {_one(avg)}"


def _host_cpu_cores(host: Optional[Dict[str, Any]] = None, *, cfg_raw: Optional[Dict[str, Any]] = None) -> int:
    from startup_verify.benchmark.desktop_baseline import host_cpu_physical_cores

    return host_cpu_physical_cores(cfg_raw)


def _pct_to_cpu_cores(percent: Any, cpu_cores: int) -> Optional[float]:
    if not isinstance(percent, (int, float)):
        return None
    return round(float(percent) / 100.0 * cpu_cores, 1)


def _fmt_cpu_cores_pair(peak_pct: Any, avg_pct: Any, *, cpu_cores: int) -> str:
    return _fmt_peak_avg(
        _pct_to_cpu_cores(peak_pct, cpu_cores),
        _pct_to_cpu_cores(avg_pct, cpu_cores),
    )


def _fmt_cpu_cores_inc(peak_pct: Any, avg_pct: Any, *, cpu_cores: int) -> str:
    return _fmt_inc_pair(
        _pct_to_cpu_cores(peak_pct, cpu_cores),
        _pct_to_cpu_cores(avg_pct, cpu_cores),
    )


def _scheme_experiment_table(rows: List[Dict[str, Any]]) -> str:
    if not rows:
        return "| — | 无实验数据 | — | — | — | — | — | — | — | — |"

    use_vs_desktop = any(r.get("data_basis") == "vs_desktop_net" for r in rows)

    def _cell(v: Any) -> str:
        if v is None or v == "None":
            return "—"
        return str(v)

    lines = []
    for r in rows:
        lat = r.get("latency_p95_ms")
        wall = r.get("wall_sec")
        perf = f"{wall}s" if wall is not None else (_fmt_latency(lat) if lat is not None else "—")
        if use_vs_desktop:
            lines.append(
                f"| {_cell(r.get('workload'))} | {_cell(r.get('concurrency'))} | "
                f"{_cell(r.get('cpu_peak_pct'))} | {_cell(r.get('cpu_avg_pct'))} | "
                f"{_cell(r.get('memory_peak_gb'))} | {_cell(r.get('memory_avg_gb'))} | "
                f"{_fmt_inc_pair(r.get('net_cpu_increment_peak_pct'), r.get('net_cpu_increment_avg_pct'), suffix='%')} | "
                f"{_fmt_inc_pair(r.get('net_memory_increment_peak_gb'), r.get('net_memory_increment_avg_gb'), suffix=' GB')} | "
                f"{perf} | {_cell(r.get('source'))} |"
            )
        else:
            lines.append(
                f"| {_cell(r.get('workload'))} | {_cell(r.get('concurrency'))} | "
                f"{_cell(r.get('cpu_peak_pct'))} | {_cell(r.get('cpu_increment_peak_pct'))} | "
                f"{_cell(r.get('memory_peak_gb'))} | {_cell(r.get('memory_increment_gb'))} | "
                f"{perf} | {_cell(r.get('source'))} |"
            )
    return "\n".join(lines)


def _parse_measured_by_n(raw: Any) -> Dict[int, Dict[str, Any]]:
    if not isinstance(raw, dict):
        return {}
    out: Dict[int, Dict[str, Any]] = {}
    for key, val in raw.items():
        if not isinstance(val, dict):
            continue
        try:
            out[int(key)] = val
        except (TypeError, ValueError):
            continue
    return out


def _fold_source_label(
    *,
    is_row_measured: bool,
    is_row_fully_measured: bool,
    fold_count: int,
    fold_total: int,
    has_extrapolation: bool,
    data_tier: str,
) -> str:
    if is_row_measured:
        if is_row_fully_measured:
            return f"实测({fold_total}/{fold_total})"
        if fold_count > 0:
            return f"部分({fold_count}/{fold_total})"
        return "实测"
    if has_extrapolation:
        return "推演"
    if data_tier == "reference_only":
        return "待实测"
    return "—"


def _scheme_unified_device_table(
    cap_rows: List[Dict[str, Any]],
    *,
    desktop_net: Optional[Dict[str, Any]],
    data_tier: str,
    cpu_cores: int = 8,
) -> str:
    if not cap_rows:
        return "| — | 无数据 | — | — | — | — | — | — |"

    has_baseline = bool(desktop_net and desktop_net.get("memory_used_gb_peak") is not None)

    def _cell(v: Any) -> str:
        if v is None or v == "None":
            return "—"
        return str(v)

    lines: List[str] = []
    for r in cap_rows:
        n = int(r.get("device_count") or 0)
        row_inc = r.get("row_increment")
        is_row_measured = bool(r.get("is_row_measured"))
        is_row_fully_measured = bool(r.get("is_row_fully_measured"))
        fold_count = int(r.get("fold_count") or 0)
        fold_total = int(r.get("fold_total") or 5)
        has_extrapolation = bool(row_inc) and not is_row_measured
        source = _fold_source_label(
            is_row_measured=is_row_measured,
            is_row_fully_measured=is_row_fully_measured,
            fold_count=fold_count,
            fold_total=fold_total,
            has_extrapolation=has_extrapolation,
            data_tier=data_tier,
        )

        if has_baseline:
            init_mem = _fmt_peak_avg(
                desktop_net.get("memory_used_gb_peak"),
                desktop_net.get("memory_used_gb_avg"),
            )
            init_cpu = _fmt_cpu_cores_pair(
                desktop_net.get("cpu_percent_peak"),
                desktop_net.get("cpu_percent_avg"),
                cpu_cores=cpu_cores,
            )
        else:
            init_mem = init_cpu = "—"

        if isinstance(row_inc, dict):
            inc_mem = _fmt_inc_pair(
                row_inc.get("memory_used_gb_peak"),
                row_inc.get("memory_used_gb_avg"),
            )
            inc_cpu = _fmt_cpu_cores_inc(
                row_inc.get("cpu_percent_peak"),
                row_inc.get("cpu_percent_avg"),
                cpu_cores=cpu_cores,
            )
        else:
            inc_mem = inc_cpu = "—"

        lines.append(
            f"| **{n}** | {source} | {init_mem} | {inc_mem} | {init_cpu} | {inc_cpu} | "
            f"**{_cell(r.get('recommended_memory_gb'))}** | {_cell(r.get('recommended_cpu_cores'))} |"
        )
    return "\n".join(lines)


def _scheme_capacity_table(rows: List[Dict[str, Any]], *, data_tier: str) -> str:
    if not rows:
        return "| — | 无容量推演 | — | — | — | — | — |"
    ref_note = "（架构参考，待实测替换）" if data_tier == "reference_only" else ""
    lines = []
    for r in rows:
        load_mem = r.get("memory_under_load_gb")
        load_mem_s = load_mem if load_mem is not None else "—"
        cpu_peak = r.get("cpu_peak_pct_estimated")
        cpu_peak_s = cpu_peak if cpu_peak is not None else "—"
        rec_cpu = r.get("recommended_cpu_cores")
        rec_cpu_s = rec_cpu if rec_cpu is not None else "—"
        lines.append(
            f"| **{r.get('device_count')}** | {r.get('memory_idle_gb', '—')} | {load_mem_s} | "
            f"**{r.get('recommended_memory_gb', '—')}** | {cpu_peak_s} | {rec_cpu_s} | "
            f"{r.get('cpu_data_source', '—')} | {r.get('memory_data_source', '—')}{ref_note} |"
        )
    return "\n".join(lines)


def _held_constant_section(held: Dict[str, Any]) -> str:
    if not held:
        return "（无固定量定义）"
    hw = held.get("host_hardware") or {}
    formula = held.get("capacity_formula_zh") or "建议 = 初始峰值 + 净增峰值"
    scale_repeats = held.get("scale_repeats_zh") or "每个 N 须完成 F1～F5 五次压测，净增/建议取算术平均"
    return f"""{held.get('method_zh', '')}

| 固定量 | 本轮取值 | 说明 |
|--------|----------|------|
| 宿主机硬件 | {hw.get('platform', '—')} · **{hw.get('cpu_physical', 8)}** 物理核（换算固定） · **{hw.get('memory_total_gb', '?')} GB** 可见 | {hw.get('note_zh', '')} |
| 初始桌面基线 | **`host_baseline_desktop.json`** | 一次采集，全员引用，不随轮次重采 |
| 标准 workload | 见下表 | 各方案必须用同一套压测 |
| 设备规模 N | **1～10 台** | 容量建议表统一维度 |
| 规模重复 | **F1～F5 五次** | {scale_repeats} |
| 容量公式 | **{formula}** | S1 实测流程，全员统一 |
| 采样隔离 | {held.get('isolation_zh', '—')} | 每方案每个 N 独立压测 |

**标准 workload（各方案不变）**

{held.get('workloads_zh', '—')}"""


def _variable_matrix_table(rows: List[Dict[str, Any]]) -> str:
    if not rows:
        return "| — | — | — | — | — |"
    lines = []
    for i, r in enumerate(rows, 1):
        lines.append(
            f"| **S{i}** | {r.get('host_layer', '—')} | {r.get('device_layer', '—')} | "
            f"{r.get('orchestration_layer', '—')} | {r.get('experiment_status', '—')} |"
        )
    return "\n".join(lines)


def _comparison_criteria_table(criteria: List[Dict[str, Any]]) -> str:
    if not criteria:
        return "| — | — |"
    return "\n".join(
        f"| {c.get('label_zh')} | {c.get('desc_zh', '—')} | 1～5 分，待实验后填写 |"
        for c in criteria
    )


def _comparison_matrix_table(
    rows: List[Dict[str, Any]], criteria: List[Dict[str, Any]]
) -> str:
    if not rows:
        return "| — | 待实验 | — |"
    crit_headers = " | ".join(c["label_zh"] for c in criteria)
    sep = "|---|" + "|".join(["---:"] * (len(criteria) + 2))
    header = f"| 方案 | 状态 | {crit_headers} | 加权总分 |"
    body = []
    for i, r in enumerate(rows, 1):
        scores = " | ".join(
            str(r.get(c["id"])) if r.get(c["id"]) is not None else "—" for c in criteria
        )
        total = r.get("weighted_total")
        total_s = f"**{total}**" if total is not None else "—"
        label = f"S{i} · {r.get('scheme_id', '').replace('_', ' ')}"
        body.append(
            f"| {label} | {r.get('status', '—')} | "
            f"{scores} | {total_s} |"
        )
    return "\n".join([header, sep, *body])


def _experiment_roadmap_table(schemes: List[Dict[str, Any]]) -> str:
    lines = []
    for i, s in enumerate(schemes, 1):
        ev = s.get("evaluation") or {}
        prereq_first = (s.get("prerequisites_zh") or ["—"])[0]
        prereq_short = prereq_first if len(prereq_first) <= 48 else prereq_first[:45] + "…"
        lines.append(
            f"| **{i}** | {s.get('scheme_id', '—')} | {s.get('experiment_phase', '—')} | "
            f"{ev.get('status_label_zh', '—')} | {prereq_short} |"
        )
    return "\n".join(lines)


def _scheme_conditions_block(conditions: Dict[str, Any]) -> str:
    if not conditions:
        return "（待该方案首轮实验前记录）"
    recorded = conditions.get("recorded")
    tag = "已记录" if recorded else "**待实验**"
    if conditions.get("desktop_baseline_net_zh"):
        return f"""| 实验条件项 | {tag} |
|------------|------|
| 宿主机硬件 | {conditions.get('host_hardware_zh', '—')} |
| 设备层状态 | {conditions.get('device_layer_state_zh', '—')} |
| 互斥运行时 | {conditions.get('other_android_runtime_zh', '—')} |
| **初始基线（未启动方案）** | {conditions.get('desktop_baseline_net_zh', '—')} |
| **启动 N 台 · 相对初始净增量** | **{conditions.get('scheme_increment_vs_desktop_zh', '—')}** |
| （参考）压测前 20s | {conditions.get('idle_baseline_zh', '—')} |
| 单台净内存增量（估算） | {conditions.get('per_device_idle_gb', '—')} GB |
| 实测设备数 | {conditions.get('measured_device_count', '—')} |

> {conditions.get('note_zh', '')}"""
    return f"""| 实验条件项 | {tag} |
|------------|------|
| 宿主机硬件 | {conditions.get('host_hardware_zh', '—')} |
| 设备层状态 | {conditions.get('device_layer_state_zh', '—')} |
| 互斥运行时 | {conditions.get('other_android_runtime_zh', '—')} |
| 空闲基线 | {conditions.get('idle_baseline_zh', '—')} |
| 单台待机内存 | {conditions.get('per_device_idle_gb', '—')} GB |
| 实测设备数 | {conditions.get('measured_device_count', '—')} |

> {conditions.get('note_zh', '')}"""


def _scheme_evaluation_block(evaluation: Dict[str, Any]) -> str:
    ev = evaluation or {}
    pros = ev.get("pros_zh") or []
    cons = ev.get("cons_zh") or []
    pros_s = "\n".join(f"- {p}" for p in pros) if pros else "- （实验完成后填写优点）"
    cons_s = "\n".join(f"- {c}" for c in cons) if cons else "- （实验完成后填写缺点）"
    verdict = ev.get("verdict_zh") or "待定"
    return f"""| 项 | 内容 |
|----|------|
| 实验状态 | **{ev.get('status_label_zh', '待实验')}** |
| 方案评语 | {verdict} |

**优点**

{pros_s}

**缺点**

{cons_s}"""


def _fmt_peak_avg(peak: Any, avg: Any) -> str:
    if peak is None and avg is None:
        return "—"
    p = "—" if peak is None else str(peak)
    a = "—" if avg is None else str(avg)
    return f"{p}/{a}"


def _vs_desktop_baseline_section(
    vs_desktop: Dict[str, Any],
    scale_round: Optional[Dict[str, Any]],
    *,
    cpu_cores: int = 8,
) -> str:
    if not vs_desktop or vs_desktop.get("available") is False:
        reason = vs_desktop.get("reason") if vs_desktop else "无 vs_desktop_baseline 数据"
        return f"> ⚠️ 桌面净基线对比未生成：{reason}\n"
    desktop_net = vs_desktop.get("desktop_baseline_net") or {}
    label = vs_desktop.get("desktop_baseline_label") or "host_baseline_desktop.json"
    method = str(vs_desktop.get("method_zh") or "").strip()
    if method.startswith("主对比："):
        method_line = f"> {method}"
    else:
        method_line = f"> **主对比口径**：{method}" if method else ""
    return f"""{method_line}

| 初始状态 | 初始内存GB(峰/均) | 初始CPU核(峰/均) |
|----------|-------------------|------------------|
| Windows 未启动方案（`{label}`） | **{_fmt_peak_avg(desktop_net.get('memory_used_gb_peak'), desktop_net.get('memory_used_gb_avg'))}** | **{_fmt_cpu_cores_pair(desktop_net.get('cpu_percent_peak'), desktop_net.get('cpu_percent_avg'), cpu_cores=cpu_cores)}** |

> **初始** = `collect_desktop_baseline.py` 采集：未开 MuMu / Appium / 实验服务，**每个采样点动态扣除当时 Cursor+钉钉 RSS**（非固定 MB）。各方案 1～10 表中的 **净增** 列为启动 N 台设备相对该初始基线的增量（每个 N 需 **F1～F5 五次**压测取平均；否则为 — 或按已测最大 N 外推）。

"""


def _render_scheme_sections(
    scheme_reports: List[Dict[str, Any]],
    *,
    vs_desktop: Optional[Dict[str, Any]] = None,
    matched_devices: int = 0,
    cpu_cores: int = 8,
    report_scheme_id: str = "",
) -> str:
    if not scheme_reports:
        return "> 未生成 scheme_reports（需重跑 `--report-only` 或完整 benchmark）。"
    parts: List[str] = []
    for idx, scheme in enumerate(scheme_reports, start=1):
        tier = scheme.get("data_tier", "")
        tier_label = scheme.get("data_tier_label_zh", tier)
        exp_rows = scheme.get("experiment_measurements") or []
        cap_rows = scheme.get("capacity_1_to_10") or []
        desktop_net = scheme.get("desktop_baseline_net") or (vs_desktop or {}).get("desktop_baseline_net")
        capacity_measured = bool(scheme.get("capacity_measured"))
        measured_by_n = scheme.get("measured_increments_by_n")
        max_measured_n = int(scheme.get("max_measured_n") or 0)
        unified_table = _scheme_unified_device_table(
            cap_rows,
            desktop_net=desktop_net,
            data_tier=tier,
            cpu_cores=cpu_cores,
        )
        prereq = "\n".join(
            f"{i + 1}. {step}" for i, step in enumerate(scheme.get("prerequisites_zh") or [])
        )
        eval_block = _scheme_evaluation_block(scheme.get("evaluation") or {})
        measured_note = ""
        parsed_measured = _parse_measured_by_n(measured_by_n)
        if parsed_measured and desktop_net:
            fold_bits = []
            for k in sorted(parsed_measured):
                entry = parsed_measured[k]
                fc = int(entry.get("fold_count") or 0)
                ft = int(entry.get("fold_total") or 5)
                if fc >= ft:
                    fold_bits.append(f"N={k} ({ft}/{ft})")
                elif fc > 0:
                    fold_bits.append(f"N={k} ({fc}/{ft})")
                else:
                    fold_bits.append(f"N={k}")
            ns = "、".join(fold_bits)
            measured_note = (
                f"> 已合并规模压测：**{ns}**（`report_*_n*_f*_*.json`；净增/建议 = F1～F5 **算术平均**）。"
                f"**初始** 列全员固定引用 `host_baseline_desktop.json`。\n"
                f"> 内存**净增均**相对初始**峰值**相减；CPU 按 **{cpu_cores} 物理核** 换算。\n"
                f"> **建议 = 初始峰值 + 净增峰值**（保留 1 位小数）。"
            )
            if max_measured_n:
                measured_note += f" N>{max_measured_n} 由 N={max_measured_n} 线性外推。"
            measured_note += "\n\n"
        elif desktop_net:
            measured_note = (
                f"> **初始** 列引用 `host_baseline_desktop.json`；本方案尚未独立实测，净增/建议为 **—**。\n\n"
            )
        parts.append(
            f"""### 方案 {idx} · {scheme.get('title_zh', '—')}

| 控制/变量 | 取值 |
|-----------|------|
| **变量 · 宿主层** | {scheme.get('host_layer', '—')} |
| **变量 · 设备层** | {scheme.get('device_layer', '—')} |
| **变量 · 编排层** | {scheme.get('orchestration_layer', '—')} |
| 数据层级 | {tier_label} |
| 实验阶段 | {scheme.get('experiment_phase', '—')} |
| 假设 | {scheme.get('hypothesis_zh', '—')} |

#### 实验前置（互斥条件）

{prereq}

#### 1～10 台设备 · CPU / 内存（实测 + 建议）

{measured_note}| N | 来源 | 初始内存GB(峰/均) | 净增vs初始GB(峰/均) | 初始CPU核(峰/均) | 净增vs初始核(峰/均) | **建议内存GB** | 建议CPU核 |
|---|------|---------------------|----------------------|-------------------|-------------------|---------------|---------|
{unified_table}

#### 优缺点评估（实验后填写）

{eval_block}

---
"""
        )
    return "\n".join(parts)


def _conclusion_section(conclusion: Dict[str, Any]) -> str:
    if not conclusion:
        return "**综合结论：待定** — 请完成全部方案实验并填写 §5 评分表。"
    winner = conclusion.get("winner_title_zh")
    if winner:
        winner_cell = f"**{winner}**（`{conclusion.get('winner_scheme_id', '')}`）"
    else:
        winner_cell = "**待定**"
    return f"""| 项 | 内容 |
|----|------|
| 评定状态 | {conclusion.get('status_zh', '待定')} |
| 进度 | 已完成 {conclusion.get('completed_count', 0)} · 部分 {conclusion.get('partial_count', 0)} · 待实验 {conclusion.get('pending_count', 0)} |
| 推荐方案 | {winner_cell} |

{conclusion.get('summary_zh', '')}

> 全部方案完成实测、优缺点与 §5 评分后，在此给出最终选型结论与业务场景推荐。"""


def _data_status_badge(status: str) -> str:
    mapping = {
        "measured": "**本机实测**",
        "partial": "**部分实测**",
        "planned": "规划/待实验",
        "architecture_only": "架构方案（待 E3/E4）",
        "out_of_scope": "未纳入",
    }
    return mapping.get(status, status)


def _platform_table(platforms: List[Dict[str, Any]]) -> str:
    lines = []
    for p in platforms:
        wsl = p.get("windows_wsl2_zh", "—")
        lines.append(
            f"| {p.get('name_zh')} | {p.get('host_os')} | {p.get('runtime_location')} | "
            f"{p.get('adb_pattern')} | {_data_status_badge(p.get('data_status', ''))} | "
            f"{wsl if wsl != '—' else '—'} | {p.get('role_zh')} |"
        )
    return "\n".join(lines)


def _combination_overview_table(combos: List[Dict[str, Any]]) -> str:
    lines = []
    for c in combos:
        win = "是" if c.get("windows_native") else "否（需 Linux/云）"
        metrics = c.get("measured_metrics_zh") or []
        m0 = metrics[0] if metrics else "—"
        lines.append(
            f"| **{c.get('id')}** | {c.get('label_zh')} | {c.get('tier')} | "
            f"{win} | {_data_status_badge(c.get('data_status', ''))} | "
            f"{c.get('device_scale')} | {m0} |"
        )
    return "\n".join(lines)


def _combination_detail_sections(combos: List[Dict[str, Any]]) -> str:
    parts: List[str] = []
    groups = [
        ("A · 本机 Windows + MuMu（可立即落地）", lambda c: str(c.get("id", "")).startswith("A")),
        ("B · Android 容器化（Redroid / Waydroid）", lambda c: str(c.get("id", "")).startswith("B")),
        ("C · 混合云（阿里云 / WeTest / 分机）", lambda c: str(c.get("id", "")).startswith("C")),
    ]
    android_names = {
        "mumu": "MuMu",
        "redroid": "Redroid",
        "waydroid": "Waydroid",
        "aliyun_cloud_device": "阿里云云真机",
        "wetest": "WeTest",
    }
    for title, pred in groups:
        parts.append(f"### {title}\n")
        for c in combos:
            if not pred(c):
                continue
            android = android_names.get(c.get("android", ""), c.get("android"))
            landing = "\n".join(f"{i + 1}. {step}" for i, step in enumerate(c.get("landing_zh") or []))
            metrics = "\n".join(f"- {m}" for m in (c.get("measured_metrics_zh") or []))
            parts.append(
                f"""#### {c.get('id')} — {c.get('label_zh')}

| 项 | 内容 |
|----|------|
| 档位 | {c.get('tier')} |
| Android 层 | {android} |
| 编排层 | {c.get('orchestration_zh')} |
| 数据状态 | {_data_status_badge(c.get('data_status', ''))} |
| 实验阶段 | {c.get('experiment')} |
| 适用 | {c.get('when_zh')} |

**组合拓扑**

```mermaid
flowchart LR
  {c.get('stack_mermaid', 'NA')}
```

**实测 / 规划指标**

{metrics}

**落地步骤**

{landing}

"""
            )
    return "\n".join(parts)


def _recommendation_section(landscape: Dict[str, Any], summary: Dict[str, Any]) -> str:
    rec = landscape.get("recommendation_zh") or {}
    counts = landscape.get("summary_counts") or {}
    matched = summary.get("matched_device_count", "?")
    return f"""| 业务阶段 | 推荐架构 | 说明 |
|----------|----------|------|
| POC / 流程验证 | **{rec.get('poc', 'A0')}** | 1～2 台 MuMu，无 Docker |
| 本机 Windows 生产 | **{rec.get('production_windows', 'A1')}** | 本轮 E1 实测 {matched} 台 MuMu |
| 编排全容器化 | **{rec.get('full_container_orchestration', 'A2')}** | E2 对比 Worker/Appium/Redis |
| 设备 >8 台 | **{rec.get('scale_out', 'A3')}** | 多 Windows + Redis |
| Android 进容器 | **{rec.get('android_in_docker', 'B1/B2')}** | 需 Linux；Redroid/Waydroid 待 E3 |
| 官方 AVD 对照 | **A4 / S4** | Google Emulator vs MuMu；**待 E3-google-avd** |
| 弹性 / 免运维硬件 | **{rec.get('cloud_elastic', 'C1/C2')}** | 阿里云 / WeTest；**待 E4** |
| 大规模混合 | **{rec.get('hybrid_scale', 'C3')}** | Win 调度 + Linux Redroid 农场 |

**数据覆盖**: 本机实测 `{', '.join(counts.get('measured') or []) or '—'}`；部分实测 `{', '.join(counts.get('partial') or []) or '—'}`；仅架构 `{', '.join(counts.get('architecture_only') or []) or '—'}`。"""


def _pending_experiments_section(landscape: Dict[str, Any]) -> str:
    e2 = landscape.get("e2_status") or {}
    e2_line = "E2 已执行" if e2.get("executed") else f"E2 未执行（{e2.get('skipped_reason', '—')}）"
    return f"""| 实验 | 覆盖架构 | 状态 |
|------|----------|------|
| E0/E1 | A0、A1 | MuMu 连通 / 并发 / RPA（见 §5） |
| E2 | A1、A2 | 本机 Docker 编排对比（见 §4） — {e2_line} |
| **E3-google-avd** | A4 / S4 | Google AVD 官方模拟器 + 同 workload 压测 — **待建** |
| **E3-wsl2-redroid** | B0 / S5 | WSL2 定制内核 + Redroid POC — **待建** |
| **E3-redroid** | B1、C3 | Linux 裸机 Redroid 密度 — **待建** |
| **E3-waydroid** | B2 | Waydroid 会话稳定性 — **待建** |
| **E4-aliyun** | C1 | 云真机 API 建连 + RPA — **待建** |
| **E4-wetest** | C2 | WeTest 设备池 + 延迟 — **待建** |

> 下表 Google AVD / Redroid / Waydroid / 阿里云 / WeTest **已纳入组合架构选型**，性能数字须等 E3/E4 补测，**不可用 MuMu 数据替代**。"""


def _tier_recommendations(report: Dict[str, Any]) -> str:
    host = report.get("host") or {}
    summary = report.get("summary") or {}
    analysis = report.get("resource_analysis") or {}
    capacity = analysis.get("capacity_estimate") or {}
    cpu_analysis = capacity.get("cpu_analysis") or {}
    profiles = capacity.get("configuration_profiles") or []
    measured = next((p for p in profiles if p.get("verified")), None)
    mem_avail = host.get("memory_available_gb")
    ocr_p95_4 = (summary.get("ocr_concurrency_p95_ms") or {}).get("4")
    matched = summary.get("matched_device_count", 0)
    per_mumu = capacity.get("per_mumu_memory_gb_estimated")
    max_cpu_obs = capacity.get("cpu_percent_peak_observed")
    ocr_max_c = (cpu_analysis.get("estimated_max_concurrency_by_cpu") or {}).get("screencap_ocr")

    stable_line = ""
    if measured:
        stable_line = (
            f"- **本机稳定上限（实测+推演）**: MuMu **{measured.get('stable_mumu_instances')}** 台；"
            f"截屏并发 **{measured.get('stable_screencap_concurrency')}**；"
            f"OCR 并发 **{measured.get('stable_ocr_concurrency')}**（CPU 饱和）；"
            f"精简 RPA 并行 **{measured.get('stable_rpa_lite_parallel')}**"
        )

    lines = [
        "### C0 — 验证 / POC（最低成本）",
        "- **架构**: 1 台 Windows + 1～2 MuMu + 单 Appium(4723) + 无 Docker Worker",
        "- **适用**: 流程打通、单机脚本验证",
        "- **设备上限**: 2 台（内存压力低）",
        "",
        "### C1 — 单机生产（本次实测主场景）",
        "- **架构**: 1 台 Windows + 4 MuMu + **单 Appium** + 可选 1 个 Docker Worker（仅编排/探测，不容器化 Android）",
        "- **适用**: 同城类 RPA、定时任务、4 路以内并发",
        f"- **实测**: {matched} 台 MuMu 在线；ADB 截屏 4 并发 p95 < 1s；OCR 4 并发 p95 ≈ {_fmt_latency(ocr_p95_4)}",
        f"- **资源**: 宿主机总内存 {host.get('memory_total_gb', '?')} GB，实验开始时可用约 {mem_avail} GB；"
        f"单 MuMu 内存约 **{per_mumu} GB**（估算）；OCR 路径 CPU 峰值 **{max_cpu_obs}%**",
        stable_line if stable_line else "",
        "- **Worker 副本**: E2 实测前建议 **1** 副本；扩到 2～4 需 E2 压测验证",
        "",
        "### C2 — 横向扩展（多机 + 容器 Worker）",
        "- **架构**: N 台 Windows 宿主机（每台 4～8 MuMu）+ 每机 1 Appium + Docker Worker 池（`replica_levels` 压测）+ Redis 队列（Phase 3）",
        "- **适用**: 设备数 >8、需隔离实验机与办公环境",
        f"- **推演**: 双机各 32GB 可稳定约 **{next((p.get('total_stable_mumu_fleet') for p in profiles if p.get('profile_id')=='dual_32gb_c2'), '?')}** 台 MuMu（外推，待实测）",
        "- **要点**: Worker 只连宿主机 adb；**Android 仍在 MuMu，不进容器**",
        "",
        "### C3 — 云 Emulator TCO（成本约束外参考）",
        "- **未实测**（`cost_driven_exclusions`）；仅作 TCO 对比，不代表不可行",
        "- 当单机内存/运维成本超过云模拟器月租 × 设备数时重新评估",
        "",
    ]
    bottleneck = capacity.get("primary_bottleneck") or summary.get("primary_resource_bottleneck")
    if bottleneck and bottleneck != "none_observed":
        lines.append(f"> **当前瓶颈提示**: `{bottleneck}`")
    return "\n".join(lines)


def render_technical_report(report: Dict[str, Any]) -> str:
    scope = report.get("research_scope") or {}
    host = report.get("host") or {}
    host_end = report.get("host_end") or {}
    suite_delta = report.get("host_suite_delta") or {}
    summary = report.get("summary") or {}
    analysis = report.get("resource_analysis") or {}
    idle = report.get("isolation") or {}
    experiments = report.get("experiments") or []
    generated = report.get("generated_at", "")

    scap_exp = _find_exp(experiments, "E1-4b")
    ocr_exp = _find_exp(experiments, "E1-2")
    lite_exp = _find_exp(experiments, "E1-1")
    e2 = _find_exp(experiments, "E2-docker")

    scap_rows = _levels_table(scap_exp)
    ocr_rows = _levels_table(ocr_exp, include_cpu_avg=True)

    capacity = analysis.get("capacity_estimate") or {}
    e2_section = _docker_section(e2, analysis.get("container_worker_scale") or [], analysis.get("container_scheme_comparison") or [])
    lite_section = _e1_lite_section(lite_exp)
    memory_guide_section = _s1_capacity_formula_section()

    idle_warn = ""
    if idle.get("host_too_noisy"):
        idle_warn = f"\n> ⚠️ **环境噪声**: {idle.get('warning_zh', '空闲 CPU 偏高')}\n"

    landscape = build_architecture_landscape(report, analysis)
    sr_raw = analysis.get("scheme_reports") or {}
    if isinstance(sr_raw, list):
        sr_data = {"schemes": sr_raw, "held_constant": {}, "variable_matrix": [], "comparison_criteria": [], "comparison_matrix": [], "conclusion": {}}
    else:
        sr_data = sr_raw
    scheme_list = sr_data.get("schemes") or []
    vs_desktop = summary.get("vs_desktop_baseline") or analysis.get("vs_desktop_baseline")
    if isinstance(vs_desktop, dict) and vs_desktop.get("workloads"):
        vs_desktop = {
            **vs_desktop,
            "workloads": [
                w for w in vs_desktop["workloads"] if w.get("workload") != "screencap_ocr"
            ],
        }
    scale_round = report.get("scale_round") or {}
    matched_devices = int(summary.get("matched_device_count") or 0)
    from startup_verify.benchmark.scheme_reports import _normalize_report_scheme_id

    report_scheme_id = _normalize_report_scheme_id(scale_round.get("scheme_id"))
    cfg_raw = (report.get("benchmark_config_path") and None) or None
    try:
        from startup_verify.benchmark.config import load_benchmark_config

        cfg_for_report = load_benchmark_config(report.get("benchmark_config_path"))
        cfg_raw = cfg_for_report.raw
    except Exception:
        cfg_raw = None

    cpu_cores = _host_cpu_cores(host, cfg_raw=cfg_raw)
    vs_desktop_section = _vs_desktop_baseline_section(vs_desktop or {}, scale_round, cpu_cores=cpu_cores)
    held_constant = sr_data.get("held_constant") or {}
    variable_matrix = sr_data.get("variable_matrix") or []
    comparison_criteria = sr_data.get("comparison_criteria") or []
    comparison_matrix = sr_data.get("comparison_matrix") or []
    conclusion = sr_data.get("conclusion") or {}

    scheme_sections = _render_scheme_sections(
        scheme_list,
        vs_desktop=vs_desktop,
        matched_devices=matched_devices,
        cpu_cores=cpu_cores,
        report_scheme_id=report_scheme_id,
    )
    held_section = _held_constant_section(held_constant)
    var_matrix_section = _variable_matrix_table(variable_matrix)
    criteria_section = _comparison_criteria_table(comparison_criteria)
    score_matrix_section = _comparison_matrix_table(comparison_matrix, comparison_criteria)
    conclusion_section = _conclusion_section(conclusion)
    roadmap_section = _experiment_roadmap_table(scheme_list)

    md = f"""# 移动设备组合架构 — 控制变量法对比实验报告

> 生成时间: {generated}  
> 原始数据: `{report.get('report_path', report.get('suite', 'benchmark JSON'))}`  
> **目标**: 固定 workload 与硬件，逐方案改变「设备层 + 编排层」，实测 CPU/内存 → 填优缺点 → 评分 → **得出最优方案**。

---

## 1. 控制变量法说明

**自变量（每方案不同）**: 宿主层 · 设备层（MuMu / **Google AVD** / Redroid / Waydroid / 云） · 编排层（Appium / Worker / Docker 栈）

**因变量（每方案必测）**: 初始/净增 CPU·内存（峰/均，扣 Cursor+钉钉）· 1～10 台建议主机配置

**铁律**: MuMu 轮次数据 **不得** 写入 Waydroid/Redroid/云方案；每方案独立开一轮，互斥关闭其他 Android 运行时。

{idle_warn}

---

## 2. 固定量（对照基准）

{held_section}

---

## 3. 变量矩阵（{len(scheme_list)} 方案对照）

| # | 宿主层 | 设备层（变量） | 编排层（变量） | 实验状态 |
|---|--------|---------------|---------------|----------|
{var_matrix_section}

---

## 4. 逐方案实验记录

{vs_desktop_section}

{scheme_sections}

---

## 5. 横向评分对比（实验后填写，1～5 分）

### 5.1 评分维度

| 维度 | 说明 | 打分 |
|------|------|------|
{criteria_section}

### 5.2 方案得分矩阵

{score_matrix_section}

---

## 6. 综合结论

{conclusion_section}

---

## 7. 实验路线（建议顺序）

| 顺序 | 方案 ID | 阶段 | 状态 | 前置摘要 |
|------|---------|------|------|----------|
{roadmap_section}

```powershell
# 方案 1～3（MuMu）
python -m startup_verify.benchmark --phase e1
python -m startup_verify.benchmark --phase e2   # 方案 2～3 容器对比

# 方案 4（Google AVD）— 待建 E3-google-avd
# 方案 5～8（Redroid/Waydroid）— 待建 E3
# 方案 9～10（阿里云/WeTest）— 待建 E4
```

---

## 附录 A · MuMu E1 原始数据（方案 1～3 依据）

### A.1 截屏 E1-4b

| 并发 | p95 | CPU峰值% | 内存GB |
|------|-----|---------|--------|
{chr(10).join(scap_rows)}

### A.2 OCR E1-2

> 已全局禁用（`benchmark_config.json` → `e1_ocr_concurrency_enabled: false`）。

### A.3 精简 RPA E1-1

{lite_section}

### A.4 内存规划公式

{memory_guide_section}

---

## 附录 B · Docker E2（方案 2～3 依据）

{e2_section}

---

## 附录 C · 待补实验索引

{_pending_experiments_section(landscape)}

复现: `python -m startup_verify.benchmark --phase all`

---

*报告由 `startup_verify.benchmark.render_report` 自动生成 · 控制变量框架见 `scheme_reports.py`*
"""
    return md


def _refresh_analysis(report: Dict[str, Any]) -> None:
    """从 JSON 重算 resource_analysis，使 --report-only 也能带上最新推演逻辑。"""
    from startup_verify.benchmark.config import DEFAULT_BENCHMARK_CONFIG, load_benchmark_config
    from startup_verify.benchmark.resource_analysis import build_resource_analysis
    from startup_verify.benchmark.run_suite import _apply_resource_summary, _summarize

    cfg_path = report.get("benchmark_config_path") or str(DEFAULT_BENCHMARK_CONFIG)
    cfg = load_benchmark_config(cfg_path)
    analysis = build_resource_analysis(report, cfg)
    report["resource_analysis"] = analysis
    if "summary" not in report:
        report["summary"] = _summarize(report)
    _apply_resource_summary(report["summary"], analysis)


def main(argv: List[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="生成设备量级技术方案 Markdown 报告")
    parser.add_argument("json_path", nargs="?", default=str(_DEFAULT_JSON))
    parser.add_argument("-o", "--output", default=str(_DEFAULT_OUT))
    args = parser.parse_args(argv)

    json_path = Path(args.json_path)
    if not json_path.is_file():
        print(f"找不到报告 JSON: {json_path}", file=sys.stderr)
        return 1

    report = json.loads(json_path.read_text(encoding="utf-8"))
    report.setdefault("report_path", str(json_path))
    _refresh_analysis(report)
    md = render_technical_report(report)
    out_path = Path(args.output)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(md, encoding="utf-8")
    print(f"已生成: {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
