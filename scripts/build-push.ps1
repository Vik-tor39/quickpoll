<#
.SYNOPSIS
    Construye y publica una versión de QuickPoll en Docker Hub.

.EXAMPLE
    .\scripts\build-push.ps1 -Version v1
    .\scripts\build-push.ps1 -Version v3-bug
    .\scripts\build-push.ps1 -Version v2 -SkipPush   # solo construir en local
#>
param(
    [Parameter(Mandatory = $true)]
    [ValidateSet("v1", "v2", "v3-bug")]
    [string]$Version,

    [string]$User = "byc12",

    # Construye sin publicar (útil para probar la imagen antes del push).
    [switch]$SkipPush
)

$ErrorActionPreference = "Stop"
$image = "$User/quickpoll:$Version"
$appDir = Join-Path $PSScriptRoot "..\app"

# v3-bug es el código de v2 con la falla activada por build arg.
$simulateBug = "false"
if ($Version -eq "v3-bug") { $simulateBug = "true" }

# 1. Mostrar desde qué commit/tag se construye, para confirmar que es el correcto.
$gitRef = git describe --tags --always --dirty
$commit = git log -1 --format="%h %s"
Write-Host "==> Imagen:        $image" -ForegroundColor Cyan
Write-Host "==> Git (describe): $gitRef" -ForegroundColor Cyan
Write-Host "==> Commit:         $commit" -ForegroundColor Cyan
Write-Host "==> SIMULATE_BUG:   $simulateBug" -ForegroundColor Cyan

# 2. Construir.
docker build `
    --build-arg "APP_VERSION=$Version" `
    --build-arg "SIMULATE_BUG=$simulateBug" `
    -t $image `
    $appDir
if ($LASTEXITCODE -ne 0) { throw "docker build falló" }
Write-Host "==> Build OK: $image" -ForegroundColor Green

# 3. Publicar.
if ($SkipPush) {
    Write-Host "==> Push omitido (-SkipPush)." -ForegroundColor Yellow
    exit 0
}
docker push $image
if ($LASTEXITCODE -ne 0) { throw "docker push falló (¿hiciste 'docker login'?)" }
Write-Host "==> Publicada: https://hub.docker.com/r/$User/quickpoll/tags" -ForegroundColor Green
