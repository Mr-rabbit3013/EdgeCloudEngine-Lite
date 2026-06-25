# 部署实验 Worker 容器并探测宿主机 ADB
# 用法（在仓库根目录）:
#   powershell -File startup_verify/docker/deploy_worker.ps1
#   powershell -File startup_verify/docker/deploy_worker.ps1 -ProbeOnly

param(
    [switch]$ProbeOnly,
    [switch]$Down
)

$ErrorActionPreference = "Stop"
$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
$ComposeFile = Join-Path $RepoRoot "startup_verify\docker\docker-compose.lab.yml"

if ($Down) {
    docker compose -f $ComposeFile down
    exit $LASTEXITCODE
}

Write-Host "[deploy] repo=$RepoRoot"
Write-Host "[deploy] compose=$ComposeFile"

if (-not $ProbeOnly) {
    docker compose -f $ComposeFile up -d --build
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
}

Write-Host "[deploy] running worker probe..."
docker compose -f $ComposeFile run --rm worker python -m startup_verify.benchmark.worker_probe
exit $LASTEXITCODE
