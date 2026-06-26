# Install custom WSL2 kernel with Android binder (Redroid / Waydroid on Windows)
param(
    [switch]$BuildOnly,
    [switch]$ApplyOnly,
    [string]$KernelDir = "D:\wsl-kernel"
)

$ErrorActionPreference = "Stop"
$LabRoot = $PSScriptRoot
$RepoRoot = (Resolve-Path (Join-Path $LabRoot "..\..")).Path
$BuildSh = "$RepoRoot/startup_verify/lab_deploy/wsl/build_wsl2_binder_kernel.sh" -replace "\\", "/"
$Drive = $RepoRoot.Substring(0, 1).ToLower()
$WslRepo = "/mnt/$Drive" + ($RepoRoot.Substring(2).Replace("\", "/"))
$WslSh = "$WslRepo/startup_verify/lab_deploy/wsl/build_wsl2_binder_kernel.sh"

function Test-BinderKernel {
    $out = wsl -d Ubuntu-22.04 -e bash -lc "zcat /proc/config.gz 2>/dev/null | grep CONFIG_ANDROID_BINDER_IPC || true" 2>&1
    return ($out -match "CONFIG_ANDROID_BINDER_IPC=y")
}

Write-Host "=== WSL2 Linux + binder kernel (Redroid/Waydroid path) ===" -ForegroundColor Cyan
Write-Host "Windows 仿 Linux 环境 = WSL2；标准内核无 binder，需编译微软 WSL 内核并打补丁。"
Write-Host ""

if (-not $ApplyOnly) {
    if (Test-BinderKernel) {
        Write-Host "[kernel] binder already enabled — skip build" -ForegroundColor Green
    } else {
        Write-Host "[kernel] building in Ubuntu WSL2 (log: tests/device_scale_lab/wsl_kernel_build.log) ..."
        Write-Host "[kernel] expect 15-40 minutes on first run."
        wsl -d Ubuntu-22.04 -e bash -lc "sed -i 's/\r$//' '$WslSh' && chmod +x '$WslSh' && bash '$WslSh'"
        if ($LASTEXITCODE -ne 0) { throw "kernel build failed — see wsl_kernel_build.log" }
    }
}

if ($BuildOnly) { exit 0 }

$bz = Join-Path $KernelDir "bzImage"
$mod = Join-Path $KernelDir "modules.vhdx"
if (-not (Test-Path $bz)) { throw "missing $bz — run build first" }
if (-not (Test-Path $mod)) { throw "missing $mod — run build first" }

$bzWin = $bz -replace "\\", "\\"
$modWin = $mod -replace "\\", "\\"
$wslconfig = Join-Path $env:USERPROFILE ".wslconfig"
$body = @"
[wsl2]
kernel=$bzWin
kernelModules=$modWin
"@

$backup = "$wslconfig.bak.$(Get-Date -Format yyyyMMddHHmmss)"
if (Test-Path $wslconfig) { Copy-Item $wslconfig $backup -Force; Write-Host "[kernel] backed up .wslconfig -> $backup" }
Set-Content -Path $wslconfig -Value $body -Encoding UTF8
Write-Host "[kernel] wrote $wslconfig"
Get-Content $wslconfig

Write-Host "[kernel] shutting down WSL to load new kernel ..."
wsl --shutdown
Start-Sleep 5

$ver = wsl -d Ubuntu-22.04 -e uname -r 2>&1
Write-Host "[kernel] uname -r: $ver"
$cfg = wsl -d Ubuntu-22.04 -e bash -lc "zcat /proc/config.gz | grep CONFIG_ANDROID_BINDER" 2>&1
Write-Host "[kernel] $cfg"

if ($cfg -notmatch "CONFIG_ANDROID_BINDER_IPC=y") {
    Write-Host "[kernel] WARN: binder not detected after reboot — check build log" -ForegroundColor Yellow
    exit 1
}

Write-Host "[kernel] OK — next: redeploy Redroid (stop AVD first, port 5555)" -ForegroundColor Green
Write-Host "  powershell -File startup_verify\lab_deploy\pull_redroid_image.ps1"
Write-Host "  adb -s emulator-5554 emu kill"
Write-Host "  docker compose -f startup_verify\lab_deploy\docker-compose.redroid.yml up -d"
