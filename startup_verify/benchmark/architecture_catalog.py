# -*- coding: utf-8 -*-
"""组合架构目录：统一描述 MuMu / Redroid / Waydroid / 云真机 / WeTest 等落地方案。"""
from __future__ import annotations

from typing import Any, Dict, List, Optional


def _find_exp(experiments: List[Dict[str, Any]], exp_id: str) -> Optional[Dict[str, Any]]:
    for item in experiments:
        if item.get("id") == exp_id:
            return item
    return None


def _fmt_ms(ms: Any) -> str:
    if not isinstance(ms, (int, float)):
        return "—"
    if float(ms) >= 1000:
        return f"~{round(float(ms) / 1000, 1)}s"
    return f"{ms} ms"


def _platform_catalog() -> List[Dict[str, Any]]:
    """Android 运行时 / 设备来源层。"""
    return [
        {
            "id": "mumu",
            "name_zh": "MuMu 商业模拟器",
            "host_os": "Windows",
            "runtime_location": "宿主机 Hyper-V 进程",
            "adb_pattern": "127.0.0.1:16384+",
            "data_status": "measured",
            "experiment": "E0/E1/E2",
            "role_zh": "本机 Windows 主路径；本轮唯一有压测数据的 Android 来源",
        },
        {
            "id": "google_avd",
            "name_zh": "Google AVD（Android Emulator）",
            "host_os": "Windows / Linux / macOS",
            "runtime_location": "宿主机 emulator 进程（qemu）",
            "adb_pattern": "emulator-5554 / 127.0.0.1:5555+",
            "data_status": "architecture_only",
            "experiment": "E3-google-avd 待建",
            "role_zh": "Android 官方模拟器；Windows 需 WHPX/Hyper-V 加速；多开资源开销大，待与 MuMu 对照实测",
        },
        {
            "id": "redroid",
            "name_zh": "Redroid",
            "host_os": "Linux（生产）/ WSL2（实验）",
            "runtime_location": "Docker 容器内 Android",
            "adb_pattern": "容器 IP:5555",
            "data_status": "architecture_only",
            "experiment": "E3 待建",
            "windows_wsl2_zh": "可经 WSL2+定制内核+binder 模块 POC，非 Windows 原生",
            "role_zh": "Android-in-Docker；**不能**像 MuMu 一样跑在 Windows Hyper-V 上；WSL2 为嵌套 Linux 实验路径",
        },
        {
            "id": "waydroid",
            "name_zh": "Waydroid",
            "host_os": "Linux（生产）/ WSL2（极难）",
            "runtime_location": "LXC/容器化 Android 系统",
            "adb_pattern": "waydroid adb / 本地 socket",
            "data_status": "architecture_only",
            "experiment": "E3 待建",
            "windows_wsl2_zh": "依赖 systemd+binder+GPU；WSL2 社区有极少数 POC，稳定性差",
            "role_zh": "轻量容器 Android；官方目标为 Linux 桌面/服务器，非 Windows",
        },
        {
            "id": "aliyun_cloud_device",
            "name_zh": "阿里云云真机 / 云手机",
            "host_os": "阿里云",
            "runtime_location": "云端物理机或云手机实例",
            "adb_pattern": "云端 ADB/WebSocket/API 隧道",
            "data_status": "architecture_only",
            "experiment": "E4 待建",
            "role_zh": "零本地 Android 内存；按实例/时长计费；EngineCore 已有阿里云 SDK 可扩展",
        },
        {
            "id": "wetest",
            "name_zh": "WeTest 云测 / 云真机",
            "host_os": "腾讯云 WeTest",
            "runtime_location": "WeTest 设备池",
            "adb_pattern": "WeTest OpenAPI + 远程调试通道",
            "data_status": "architecture_only",
            "experiment": "E4 待建",
            "role_zh": "托管设备池 + 自动化；适合快速验证，需 API 接入与网络延迟评估",
        },
        {
            "id": "physical_usb",
            "name_zh": "USB 真机",
            "host_os": "Windows",
            "runtime_location": "USB 连接实体手机",
            "adb_pattern": "serial:xxxx",
            "data_status": "out_of_scope",
            "experiment": "未纳入",
            "role_zh": "稳定性高、规模扩展差；本轮未测",
        },
    ]


def _combination_architectures() -> List[Dict[str, Any]]:
    """组合架构落地方案（编排层 × Android 层）。"""
    return [
        {
            "id": "A0",
            "tier": "验证 POC",
            "label_zh": "Windows + MuMu + 宿主机 Appium",
            "android": "mumu",
            "orchestration_zh": "无 Docker；Python/Appium 直驱",
            "stack_mermaid": "Win --> MuMu --> Appium4723 --> RPA",
            "windows_native": True,
            "data_status": "partial",
            "experiment": "E0/E1",
            "device_scale": "1～2 台",
            "when_zh": "流程打通、最低成本验证",
            "landing_zh": [
                "安装 MuMu + adb connect",
                "单 Appium 4723，`verify_config.json` 配设备",
                "直接跑 `startup_verify` 或 benchmark E1",
            ],
        },
        {
            "id": "A1",
            "tier": "单机生产",
            "label_zh": "Windows + MuMu×N + Appium + Docker Worker",
            "android": "mumu",
            "orchestration_zh": "Worker 容器连 host.docker.internal:5037",
            "stack_mermaid": "subgraph Win[Windows]\n  MuMu[MuMu xN]\n  Appium[Appium 4723]\nend\nsubgraph Docker\n  Worker[Worker x1]\nend\nWorker -->|adb| MuMu\nAppium --> MuMu",
            "windows_native": True,
            "data_status": "measured",
            "experiment": "E1 + E2",
            "device_scale": "4 台（本机实测）",
            "when_zh": "同城 RPA、定时任务、本机 Windows 生产",
            "landing_zh": [
                "MuMu×4 在线，adb connect 全部端口",
                "宿主机 Appium 4723（E1 RPA 实测路径）",
                "Docker Desktop + `docker-compose.lab.yml` Worker×1",
                "benchmark: `python -m startup_verify.benchmark --phase all`",
            ],
        },
        {
            "id": "A2",
            "tier": "单机生产 · 编排全容器",
            "label_zh": "Windows + MuMu + Worker + Appium + Redis 容器",
            "android": "mumu",
            "orchestration_zh": "E2 方案 C1/C2：编排层全进 Docker，Android 仍 MuMu",
            "stack_mermaid": "MuMu@Win --> adb5037\nDocker: Worker + Appium4724 + Redis",
            "windows_native": True,
            "data_status": "partial",
            "experiment": "E2 stack_*",
            "device_scale": "4 台 MuMu + 多 Worker 副本",
            "when_zh": "希望编排与业务进程隔离、便于扩 Worker",
            "landing_zh": [
                "沿用 A1 的 MuMu + adb",
                "E2 跑 `stack_worker_appium` / `stack_full`",
                "Appium 容器映射 **4724**（避免与宿主机 4723 冲突）",
            ],
        },
        {
            "id": "A3",
            "tier": "横向扩展",
            "label_zh": "多 Windows 机 + 每机 MuMu 集群 + Redis 队列",
            "android": "mumu",
            "orchestration_zh": "每机 Worker 池 + 中心 Redis/调度",
            "stack_mermaid": "Win1[Win+MuMu] & Win2[Win+MuMu] --> Redis --> Scheduler",
            "windows_native": True,
            "data_status": "planned",
            "experiment": "Phase3 待建",
            "device_scale": "8～16+ 台",
            "when_zh": "单机内存不足、需分机",
            "landing_zh": [
                "复制 A1 单机栈到 N 台 Windows",
                "启用 compose profile `queue` 中 Redis",
                "任务分片：每 Worker 绑定 device_id 子集",
            ],
        },
        {
            "id": "A4",
            "tier": "官方模拟器对照",
            "label_zh": "Windows + Google AVD×N + 宿主机 Appium",
            "android": "google_avd",
            "orchestration_zh": "无 Docker；emulator + adb + Appium 直驱",
            "stack_mermaid": "Win --> AVD[Google AVD xN] --> Appium4723 --> RPA",
            "windows_native": True,
            "data_status": "architecture_only",
            "experiment": "E3-google-avd 待建",
            "device_scale": "1～4 实例（待测，受内存限制）",
            "when_zh": "需要官方 Android 镜像、与 MuMu 做控制变量对照",
            "landing_zh": [
                "运行 `setup_appium_env_win.bat` 或手动安装 SDK emulator + 系统镜像",
                "启用 WHPX；`avdmanager` 创建 AVD，多实例用 `-port` 区分",
                "`adb devices` 确认 `emulator-5554` 等；更新 `verify_config.json` 设备 ID",
                "关闭 MuMu 等其它模拟器后跑 benchmark E3-google-avd（待建）",
                "**待补**: 与 S1 MuMu 同 workload 压测对比 CPU/内存",
            ],
        },
        {
            "id": "B0",
            "tier": "Android 容器化 · WSL2 实验",
            "label_zh": "Windows 10/11 + WSL2 + Redroid（非生产）",
            "android": "redroid",
            "orchestration_zh": "WSL2 内 Docker（privileged）+ 定制内核 binder_linux",
            "stack_mermaid": "Win --> WSL2[Ubuntu WSL2] --> Docker --> Redroid",
            "windows_native": False,
            "windows_wsl2_experimental": True,
            "data_status": "architecture_only",
            "experiment": "E3-wsl2-redroid 待建",
            "device_scale": "POC 1～2 实例",
            "when_zh": "必须在 Windows 本机试 Android-in-Docker、可接受高运维成本",
            "landing_zh": [
                "Win10/11 启用 WSL2 + Ubuntu，**非** Docker Desktop 默认后端即可",
                "编译/安装带 **binder_linux、ashmem** 的 WSL2 定制内核（微软默认内核不含）",
                "在 WSL2 内 `docker run --privileged redroid/redroid`，adb connect WSL IP",
                "Windows 侧 adb/Worker 连 WSL2 网络 IP（非 host.docker.internal 同一模型）",
                "GPU/音频/多实例稳定性无保障 — **仅技术验证，未纳入本轮 benchmark**",
            ],
        },
        {
            "id": "B1",
            "tier": "Android 容器化",
            "label_zh": "Linux + Redroid×M + Win/ Linux Worker",
            "android": "redroid",
            "orchestration_zh": "privileged Docker + adb connect 各 Redroid",
            "stack_mermaid": "Linux --> Redroid1 & Redroid2\nWorker --> adb --> Redroid",
            "windows_native": False,
            "data_status": "architecture_only",
            "experiment": "E3-redroid 待建",
            "device_scale": "理论高于 MuMu 密度（待测）",
            "when_zh": "需要一机多 Android 实例、可接受 Linux 运维",
            "landing_zh": [
                "准备 Linux 宿主机（KVM、binder 内核）",
                "docker run redroid/redroid，adb connect",
                "Windows 侧 Worker 可远程连 Linux adb",
                "**待补**: E3 容器密度/延迟压测",
            ],
        },
        {
            "id": "B2",
            "tier": "Android 容器化",
            "label_zh": "Linux + Waydroid + 编排 Worker",
            "android": "waydroid",
            "orchestration_zh": "Waydroid session + waydroid adb",
            "stack_mermaid": "Linux --> Waydroid --> Appium/Worker",
            "windows_native": False,
            "data_status": "architecture_only",
            "experiment": "E3-waydroid 待建",
            "device_scale": "待测",
            "when_zh": "桌面级 Android 容器、与主机 GPU 共享",
            "landing_zh": [
                "Linux 安装 Waydroid + binder 模块（**不推荐优先在 WSL2 尝试**）",
                "waydroid session start，对接 Appium",
                "WSL2 上 Waydroid 缺 systemd/GPU 集成，实际几乎不可用于生产",
                "**待补**: 与 Redroid 对比实验",
            ],
        },
        {
            "id": "C1",
            "tier": "混合云",
            "label_zh": "Windows 编排 + 阿里云云真机",
            "android": "aliyun_cloud_device",
            "orchestration_zh": "本地 Worker/调度 + 阿里云 API 取设备",
            "stack_mermaid": "Win[Worker/Appium] -->|API/ADB隧道| Aliyun[云真机池]",
            "windows_native": True,
            "data_status": "architecture_only",
            "experiment": "E4-cloud 待建",
            "device_scale": "按云实例数弹性",
            "when_zh": "本地内存/CPU 不足、需弹性扩容",
            "landing_zh": [
                "开通阿里云云手机/云真机实例",
                "EngineCore `cloud_rpa_ext` 扩展接入（仓库已有 SDK 依赖）",
                "benchmark 增加 E4：API 建连延迟、单会话 RPA 成功率",
                "**待补**: 云真机并发与计费模型实测",
            ],
        },
        {
            "id": "C2",
            "tier": "混合云",
            "label_zh": "Windows 编排 + WeTest 云测设备",
            "android": "wetest",
            "orchestration_zh": "WeTest OpenAPI 申请设备 + 远程 ADB",
            "stack_mermaid": "Win[Worker] -->|WeTest API| WeTest[设备池]",
            "windows_native": True,
            "data_status": "architecture_only",
            "experiment": "E4-wetest 待建",
            "device_scale": "按 WeTest 配额",
            "when_zh": "快速接入托管设备、少运维",
            "landing_zh": [
                "注册 WeTest 企业账号，获取 API Key",
                "封装设备申请/释放 adapter 接入 device_runner",
                "benchmark E4：网络 RTT + 截屏/OCR 延迟",
                "**待补**: 与 A1 本机 MuMu 性能对照",
            ],
        },
        {
            "id": "C3",
            "tier": "混合 · 最佳密度",
            "label_zh": "Windows 调度 + Linux Redroid 农场",
            "android": "redroid",
            "orchestration_zh": "Win 中控 + Linux 多 Redroid 节点",
            "stack_mermaid": "Win[Scheduler] --> Linux1[Redroid xN] & Linux2[Redroid xN]",
            "windows_native": False,
            "data_status": "architecture_only",
            "experiment": "E3+E4 待建",
            "device_scale": "大规模（待测）",
            "when_zh": "设备数 >16、需容器化 Android 且保留 Windows 开发机",
            "landing_zh": [
                "Linux 农场跑 Redroid（B1）",
                "Windows 仅跑调度/监控/CI",
                "统一 adb 路由或 HTTP 网关",
            ],
        },
    ]


def _inject_measured_metrics(
    arch: Dict[str, Any],
    *,
    summary: Dict[str, Any],
    capacity: Dict[str, Any],
    scheme_rows: List[Dict[str, Any]],
    matched: int,
) -> Dict[str, Any]:
    row = dict(arch)
    metrics: List[str] = []
    aid = arch.get("id")

    if aid == "A0":
        metrics.append(f"E0 设备匹配 {matched} 台")
    if aid == "A1":
        sc = (summary.get("screencap_concurrency_p95_ms") or {}).get("4")
        rpa = capacity.get("rpa_lite_measured") or {}
        if sc:
            metrics.append(f"截屏 c=4 p95 {_fmt_ms(sc)}")
        if rpa.get("elapsed_ms"):
            metrics.append(
                f"RPA {rpa.get('success_count')}/{rpa.get('device_count')} "
                f"@ {round(float(rpa['elapsed_ms']) / 1000, 1)}s"
            )
        n4_idle = next(
            (
                r.get("recommended_host_memory_gb_idle")
                for r in (capacity.get("result_scopes") or {})
                .get("no_ocr", {})
                .get("device_memory_plan_1_to_10", [])
                if r.get("device_count") == 4
            ),
            None,
        )
        if n4_idle:
            metrics.append(f"4台建议主机 {n4_idle} GB（生产公式）")
        w1 = next((s for s in scheme_rows if s.get("scheme_id") == "worker_x1"), None)
        if w1:
            metrics.append(
                f"E2 Worker×1 探针 OK={w1.get('probe_ok')} "
                f"宿主机内存Δ={w1.get('host_mem_delta_gb', '—')} GB"
            )

    if aid == "A2":
        for sid in ("stack_worker_appium", "stack_full", "appium_container"):
            hit = next((s for s in scheme_rows if s.get("scheme_id") == sid), None)
            if hit:
                metrics.append(
                    f"E2 {hit.get('label_zh', sid)}: OK={hit.get('probe_ok')} "
                    f"容器内存={hit.get('docker_memory_gb', '—')} GB"
                )

    if metrics:
        row["measured_metrics_zh"] = metrics
    else:
        row["measured_metrics_zh"] = ["**尚无 benchmark 实测**（见 §7 待补实验）"]
    return row


def build_architecture_landscape(
    report: Dict[str, Any],
    analysis: Dict[str, Any],
) -> Dict[str, Any]:
    summary = report.get("summary") or {}
    capacity = analysis.get("capacity_estimate") or {}
    scheme_rows = analysis.get("container_scheme_comparison") or []
    matched = int(summary.get("matched_device_count") or 0)
    experiments = report.get("experiments") or []
    e2 = _find_exp(experiments, "E2-docker")

    platforms = _platform_catalog()
    combinations = [
        _inject_measured_metrics(
            a,
            summary=summary,
            capacity=capacity,
            scheme_rows=scheme_rows,
            matched=matched,
        )
        for a in _combination_architectures()
    ]

    measured_ids = [c["id"] for c in combinations if c.get("data_status") == "measured"]
    partial_ids = [c["id"] for c in combinations if c.get("data_status") == "partial"]
    planned_ids = [
        c["id"]
        for c in combinations
        if c.get("data_status") in ("architecture_only", "planned", "out_of_scope")
    ]

    return {
        "platforms": platforms,
        "combinations": combinations,
        "e2_status": {
            "executed": bool(e2 and not e2.get("skipped")),
            "skipped_reason": (e2 or {}).get("reason"),
            "scheme_count": len(scheme_rows),
        },
        "recommendation_zh": {
            "poc": "A0",
            "production_windows": "A1",
            "full_container_orchestration": "A2",
            "scale_out": "A3",
            "android_in_docker": "B1 Linux 生产 / B0 WSL2 实验（E3）",
            "cloud_elastic": "C1 阿里云 / C2 WeTest（E4）",
            "hybrid_scale": "C3",
        },
        "summary_counts": {
            "measured": measured_ids,
            "partial": partial_ids,
            "architecture_only": planned_ids,
        },
        "wsl2_android_path_md": _wsl2_android_path_markdown(),
    }


def _wsl2_android_path_markdown() -> str:
    return """Windows 10/11 的「仿 Linux」指 **WSL2（轻量虚拟机 + Linux 内核）**，不是把 Windows 变成 Linux。

| 对比项 | MuMu（A 路线） | Redroid / Waydroid（B 路线） |
|--------|----------------|------------------------------|
| 虚拟化栈 | Windows **Hyper-V** | Linux **binder + 容器** |
| 在纯 Windows 上 | ✅ 原生支持 | ❌ 无官方 Windows 版 |
| 在 WSL2 上 | 不适用 | ⚠️ **理论可 POC**，见架构 **B0** |
| Docker Desktop for Windows | Worker 容器（已测 E2） | **不能**直接跑 Redroid（缺 binder/privileged 完整能力） |
| 生产建议 | ✅ 本机 RPA 首选 | Linux 裸机/云主机；WSL2 仅实验 |

**Redroid 在 WSL2 上的条件（社区 POC，非微软官方）**
1. 安装 WSL2 + Ubuntu
2. 替换为含 `binder_linux` 模块的 **定制 WSL2 内核**
3. 在 WSL2 **内部**运行 Docker Engine（或 podman），`--privileged` 启动 Redroid
4. Windows 通过 WSL 网卡 IP 做 `adb connect`

**Waydroid 在 WSL2 上**：比 Redroid 更困难（强依赖 systemd、LXC、GPU/会话集成），** practically 几乎不可用于生产**，Linux 裸机才是正路。

> 因此：不是「Windows 绝对不能」，而是 **没有 Windows 原生 Redroid/Waydroid**；WSL2 是嵌套 Linux 的实验通道，运维和稳定性成本远高于 MuMu，故本轮 benchmark 未测 B0。"""
