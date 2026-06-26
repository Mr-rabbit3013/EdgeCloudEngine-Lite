# 实验环境部署（WSL2 / Google AVD / Redroid / Waydroid）

MuMu、Docker、ADB、Appium 已有；本目录补齐 **方案 S4～S8** 所需组件。

## 一键部署

```powershell
# 在仓库根目录
powershell -ExecutionPolicy Bypass -File startup_verify\lab_deploy\deploy_lab_stack.ps1

# 或
python -m startup_verify.benchmark --deploy-lab

# 仅检查
python -m startup_verify.benchmark --preflight
```

## 分项命令

| 组件 | 命令 | 方案 |
|------|------|------|
| WSL Ubuntu 22.04 | `install_wsl_ubuntu.ps1` | S5～S8 |
| Google AVD | `install_google_avd.ps1` + `start_google_avd.ps1` | S4 |
| Redroid | `docker compose -f docker-compose.redroid.yml up -d` | S5/S7 |
| Redroid (WSL) | `wsl -d Ubuntu-22.04 bash startup_verify/lab_deploy/wsl/setup_redroid.sh` | 备用 |
| Waydroid (WSL) | `wsl -d Ubuntu-22.04 bash startup_verify/lab_deploy/wsl/setup_waydroid.sh` | S6/S8 |

## Google AVD（已完成本机配置）

- SDK: `D:\software\android_sdk\android-sdk-windows`
- AVD 名称: `lab_avd_google_29`（API 29, x86_64, RAM 2048MB）
- 设备 ID: `emulator-5554`
- 跑 E3 前：关闭 MuMu，将 `verify_config.avd.example.json` 复制为 `verify_config.json`

## Redroid 注意

- 镜像约 **850MB**；国内建议 `pull_redroid_image.ps1`（华为镜像，约 1 分钟），勿用 Docker Hub 直连（易卡在 ~20%）。
- Windows Docker **标准内核无 binder**，容器可 `Up` 但 Android 无法完成启动（logcat: `Binder driver could not be opened`）；需 WSL2 **定制内核**（binder_linux）或 Linux 裸机（方案 S7）。
- **端口冲突**：Google AVD 占用 `5554+5555`，测 Redroid 前需 `adb -s emulator-5554 emu kill`。
- adb 连接: `adb connect 127.0.0.1:5555`

## Waydroid 注意

- 标准 WSL2 **无 systemd / binder**，`setup_waydroid.sh` 常会失败。
- 生产向请在 **Linux 裸机**（方案 S8）安装；WSL 仅作技术验证。

## Windows 仿 Linux：WSL2 + 定制 binder 内核（Redroid / Waydroid）

Windows 没有「真 Linux」，但 **WSL2** 是轻量 Linux 虚拟机（与 Ubuntu、Docker Desktop **共享同一内核**）。  
标准微软内核不含 Android `binder`，Redroid/Waydroid 会失败；需编译带 binder 的 WSL 内核：

```powershell
# 一键：WSL 内编译（约 15～40 分钟）+ 写入 %USERPROFILE%\.wslconfig + 重启 WSL
powershell -ExecutionPolicy Bypass -File startup_verify\lab_deploy\install_wsl2_binder_kernel.ps1

# 仅编译 / 仅应用已有 D:\wsl-kernel\bzImage
powershell -File startup_verify\lab_deploy\install_wsl2_binder_kernel.ps1 -BuildOnly
powershell -File startup_verify\lab_deploy\install_wsl2_binder_kernel.ps1 -ApplyOnly
```

日志：`tests/device_scale_lab/wsl_kernel_build.log`  
产物：`D:\wsl-kernel\bzImage`、`D:\wsl-kernel\modules.vhdx`

内核就绪后重新部署 Redroid（先关 AVD 释放 5555）：

```powershell
adb -s emulator-5554 emu kill
powershell -File startup_verify\lab_deploy\pull_redroid_image.ps1
docker compose -f startup_verify\lab_deploy\docker-compose.redroid.yml up -d
adb connect 127.0.0.1:5555
```

Waydroid 另需 WSL 内 **systemd**（`/etc/wsl.conf` 中 `systemd=true`），稳定性仍差，优先验证 Redroid。

## 实验互斥

每轮实验前只保留**一种**设备层运行时：

- 测 MuMu → 关 AVD / Redroid / Waydroid
- 测 Google AVD → 关 MuMu / Redroid
- 测 Redroid → 关 MuMu / AVD
