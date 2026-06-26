# Pull redroid/redroid:11.0.0-latest — Docker Hub 在国内常卡住，优先华为镜像
param(
    [string]$Tag = "11.0.0-latest"
)

$ErrorActionPreference = "Stop"
$Official = "redroid/redroid:$Tag"
$Mirror = "swr.cn-north-4.myhuaweicloud.com/ddn-k8s/docker.io/redroid/redroid:$Tag"

if (docker image inspect $Official 2>$null) {
    Write-Host "[redroid] image already present: $Official"
    exit 0
}

Write-Host "[redroid] pulling via Huawei mirror (faster in CN) ..."
docker pull $Mirror
if ($LASTEXITCODE -ne 0) {
    Write-Host "[redroid] mirror failed, trying Docker Hub ..."
    docker pull $Official
}
docker tag $Mirror $Official 2>$null
Write-Host "[redroid] ready: $Official"
