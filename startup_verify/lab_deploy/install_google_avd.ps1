# 安装 Google AVD 运行环境：emulator + cmdline-tools + 创建 lab_avd_google_29
param(
    [string]$SdkRoot = "D:\software\android_sdk\android-sdk-windows",
    [string]$AvdName = "lab_avd_google_29"
)

$ErrorActionPreference = "Stop"
$env:ANDROID_SDK_ROOT = $SdkRoot
$env:ANDROID_HOME = $SdkRoot

Write-Host "[avd] SDK=$SdkRoot"

$legacySdk = Join-Path $SdkRoot "tools\bin\sdkmanager.bat"
if (Test-Path $legacySdk) {
    Write-Host "[avd] 安装 emulator / platform-tools ..."
    cmd /c "echo y| `"$legacySdk`" emulator platform-tools" | Out-Host
}

$avdMgr = Join-Path $SdkRoot "cmdline-tools\latest\bin\avdmanager.bat"
if (-not (Test-Path $avdMgr)) {
    $zip = Join-Path (Split-Path $SdkRoot) "commandlinetools-win.zip"
    Write-Host "[avd] 下载 cmdline-tools ..."
    $ProgressPreference = "SilentlyContinue"
    Invoke-WebRequest -Uri "https://dl.google.com/android/repository/commandlinetools-win-11076708_latest.zip" -OutFile $zip
    $dst = Join-Path $SdkRoot "cmdline-tools"
    New-Item -ItemType Directory -Force -Path $dst | Out-Null
    Expand-Archive -Path $zip -DestinationPath $dst -Force
    if (Test-Path "$dst\cmdline-tools") { Move-Item "$dst\cmdline-tools" "$dst\latest" -Force }
}

$androidBat = Join-Path $SdkRoot "tools\android.bat"
$list = & $androidBat list avd 2>&1 | Out-String
if ($list -match [regex]::Escape($AvdName)) {
    Write-Host "[avd] 已存在 AVD: $AvdName"
} else {
    Write-Host "[avd] 创建 AVD $AvdName (API 29 google_apis x86_64) ..."
    cmd /c "echo no| `"$androidBat`" create avd -n $AvdName -t android-29 -g google_apis -b x86_64 -f" | Out-Host
}

$cfgIni = Join-Path $env:USERPROFILE ".android\avd\$AvdName.avd\config.ini"
if (Test-Path $cfgIni) {
    (Get-Content $cfgIni) -replace "hw.ramSize=\d+", "hw.ramSize=2048" -replace "vm.heapSize=\d+", "vm.heapSize=256" |
        Set-Content $cfgIni -Encoding UTF8
    Write-Host "[avd] 已设置 RAM=2048MB"
}

Write-Host "[avd] 完成。启动: powershell -File startup_verify\lab_deploy\start_google_avd.ps1"
