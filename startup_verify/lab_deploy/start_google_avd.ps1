# Start Google AVD (scheme S4) - default port 5554
param(
    [string]$AvdName = "lab_avd_google_29",
    [int]$Port = 5554,
    [switch]$Headless = $true
)

$ErrorActionPreference = "Stop"
$sdk = $env:ANDROID_SDK_ROOT
if (-not $sdk) {
    $cfg = Join-Path $PSScriptRoot "..\..\auto_engine_appium_config.json"
    if (Test-Path $cfg) {
        $sdk = (Get-Content $cfg -Raw | ConvertFrom-Json).android_sdk_root -replace "/", "\"
    }
}
if (-not $sdk) { $sdk = "D:\software\android_sdk\android-sdk-windows" }
$emulator = Join-Path $sdk "emulator\emulator.exe"
if (-not (Test-Path $emulator)) { throw "emulator not found: $emulator (run install_google_avd.ps1 first)" }

$emuArgs = @("-avd", $AvdName, "-port", "$Port", "-no-snapshot-save")
if ($Headless) { $emuArgs += @("-no-window", "-gpu", "swiftshader_indirect") }

Write-Host "[avd] starting $AvdName on port $Port ..."
Start-Process -FilePath $emulator -ArgumentList $emuArgs -WindowStyle Hidden
Start-Sleep -Seconds 10

$adb = Join-Path $sdk "platform-tools\adb.exe"
if (-not (Test-Path $adb)) { $adb = "adb" }
& $adb connect "127.0.0.1:$Port" | Out-Host
& $adb devices -l
Write-Host "[avd] device id: emulator-$Port"
