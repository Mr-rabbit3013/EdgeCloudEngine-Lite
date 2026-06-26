# Deploy missing lab services: WSL Ubuntu, Google AVD, Redroid, Waydroid (optional)
param(
    [switch]$SkipWaydroid,
    [switch]$SkipAvdStart,
    [switch]$PreflightOnly
)

$ErrorActionPreference = "Stop"
$LabRoot = $PSScriptRoot
$RepoRoot = (Resolve-Path (Join-Path $LabRoot "..\..")).Path

function Test-Cmd($name) {
    $null -ne (Get-Command $name -ErrorAction SilentlyContinue)
}

function Write-Status($label, $ok, $detail) {
    $mark = if ($ok) { "OK" } else { "MISSING" }
    Write-Host ("[{0}] {1,-24} {2}" -f $mark, $label, $detail)
}

Write-Host "=== Lab environment preflight ===" -ForegroundColor Cyan

$dockerOk = $false
if (Test-Cmd docker) {
    docker info 2>$null | Out-Null
    $dockerOk = ($LASTEXITCODE -eq 0)
}
$dockerDetail = if ($dockerOk) { "daemon running" } else { "start Docker Desktop" }
Write-Status "Docker" $dockerOk $dockerDetail

$adbOk = Test-Cmd adb
if ($adbOk) {
    $adbVer = (adb version 2>&1 | Select-Object -First 1)
} else {
    $adbVer = "not found"
}
Write-Status "ADB" $adbOk $adbVer

$wslList = (wsl -l -v 2>&1 | ForEach-Object { $_ -replace "`0", "" }) -join "`n"
$ubuntuOk = $wslList -match "Ubuntu-22.04"
$ubuntuDetail = if ($ubuntuOk) { "installed" } else { "not installed" }
Write-Status "WSL Ubuntu-22.04" $ubuntuOk $ubuntuDetail

$sdk = "D:\software\android_sdk\android-sdk-windows"
$cfgPath = Join-Path $RepoRoot "auto_engine_appium_config.json"
if (Test-Path $cfgPath) {
    $sdk = ((Get-Content $cfgPath -Raw | ConvertFrom-Json).android_sdk_root) -replace "/", "\"
}
$emuOk = Test-Path (Join-Path $sdk "emulator\emulator.exe")
Write-Status "Google Emulator" $emuOk $sdk

$avdIni = Join-Path $env:USERPROFILE ".android\avd\lab_avd_google_29.ini"
$avdOk = Test-Path $avdIni
$avdDetail = if ($avdOk) { "created" } else { "not created" }
Write-Status "AVD lab_avd_google_29" $avdOk $avdDetail

$redroidOk = $false
if ($dockerOk) {
    $names = docker ps --format "{{.Names}}" 2>$null
    if ($names -match "lab_redroid") { $redroidOk = $true }
}
Write-Status "Redroid container" $redroidOk "lab_redroid port 5555"

if ($PreflightOnly) { exit 0 }

Write-Host ""
Write-Host "=== Deploy ===" -ForegroundColor Cyan

if (-not $ubuntuOk) {
    & (Join-Path $LabRoot "install_wsl_ubuntu.ps1")
}

if (-not $dockerOk) {
    $dd = "C:\Program Files\Docker\Docker\Docker Desktop.exe"
    if (Test-Path $dd) {
        Write-Host "[deploy] Starting Docker Desktop ..."
        Start-Process $dd
        $deadline = (Get-Date).AddMinutes(3)
        while ((Get-Date) -lt $deadline) {
            docker info 2>$null | Out-Null
            if ($LASTEXITCODE -eq 0) { $dockerOk = $true; break }
            Start-Sleep 5
        }
    }
}

if (-not $emuOk -or -not $avdOk) {
    & (Join-Path $LabRoot "install_google_avd.ps1")
}

if (-not $SkipAvdStart) {
    $dev = adb devices 2>&1 | Out-String
    if ($dev -notmatch "emulator-5554") {
        & (Join-Path $LabRoot "start_google_avd.ps1")
    }
}

docker info 2>$null | Out-Null
if ($LASTEXITCODE -eq 0) {
    Write-Host "[deploy] Redroid via Docker ..."
    & (Join-Path $LabRoot "pull_redroid_image.ps1")
    $compose = Join-Path $LabRoot "docker-compose.redroid.yml"
    docker compose -f $compose up -d 2>&1 | Out-Host
    Start-Sleep 12
    adb connect 127.0.0.1:5555 2>&1 | Out-Host
}

$wslList = wsl -l -v 2>&1 | Out-String
if ($wslList -like "*Ubuntu-22.04*") {
    $drive = $RepoRoot.Substring(0, 1).ToLower()
    $rest = $RepoRoot.Substring(2).Replace("\", "/")
    $wslRepo = "/mnt/$drive$rest"
    Write-Host "[deploy] WSL Redroid script (fallback path) ..."
    $redroidSh = "$wslRepo/startup_verify/lab_deploy/wsl/setup_redroid.sh"
    wsl -d Ubuntu-22.04 -e bash -lc "chmod +x '$redroidSh'; bash '$redroidSh'" 2>&1 | Out-Host

    if (-not $SkipWaydroid) {
        Write-Host "[deploy] WSL Waydroid (experimental, may fail on stock WSL2) ..."
        $waydroidSh = "$wslRepo/startup_verify/lab_deploy/wsl/setup_waydroid.sh"
        wsl -d Ubuntu-22.04 -e bash -lc "bash '$waydroidSh'" 2>&1 | Out-Host
    }
}

Write-Host ""
Write-Host "=== Post-deploy preflight ===" -ForegroundColor Cyan
& $PSCommandPath -PreflightOnly
