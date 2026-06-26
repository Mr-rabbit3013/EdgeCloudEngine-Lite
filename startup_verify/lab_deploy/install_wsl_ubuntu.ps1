# 安装 Ubuntu WSL2（Redroid / Waydroid 实验用）
param(
    [string]$Distro = "Ubuntu-22.04"
)

$ErrorActionPreference = "Stop"
$list = wsl -l -v 2>&1 | Out-String
if ($list -match [regex]::Escape($Distro)) {
    Write-Host "[wsl] 已安装: $Distro"
} else {
    Write-Host "[wsl] 安装 $Distro ..."
    wsl --install -d $Distro --no-launch
}

wsl -l -v
Write-Host "[wsl] 首次使用请: wsl -d $Distro"
Write-Host "[wsl] Redroid: wsl -d $Distro bash startup_verify/lab_deploy/wsl/setup_redroid.sh"
Write-Host "[wsl] Waydroid: wsl -d $Distro bash startup_verify/lab_deploy/wsl/setup_waydroid.sh"
