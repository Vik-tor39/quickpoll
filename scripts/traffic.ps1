<#
.SYNOPSIS
    Mide qué versión de QuickPoll responde y con qué código HTTP, desde DENTRO del clúster.

.DESCRIPTION
    Lanza un pod temporal con curl que hace N peticiones GET /api/poll al Service
    indicado y agrupa las respuestas por "código HTTP - versión" (header X-App-Version).

    Se ejecuta dentro del clúster (y no con kubectl port-forward) porque
    port-forward se conecta a UN solo pod y no mostraría el reparto real de
    tráfico entre versiones que hace el Service.

.EXAMPLE
    .\scripts\traffic.ps1                                  # 50 peticiones al servicio de usuarios
    .\scripts\traffic.ps1 -Svc quickpoll-canary-preview -N 20
    .\scripts\traffic.ps1 -Svc quickpoll-bg-active -N 30

    Salida de ejemplo:   40 200-v1
                         10 200-v2
#>
param(
    [string]$Svc = "quickpoll-canary",
    [int]$N = 50,
    [string]$Namespace = "quickpoll"
)

# Script sh que corre dentro del pod. NO lleva comillas dobles: Windows
# PowerShell 5.1 las rompe al pasar argumentos a programas nativos (kubectl).
# Cada curl abre una conexión nueva, así el Service reparte cada petición.
$sh = @'
for i in $(seq 1 __N__); do curl -s -o /dev/null --max-time 3 -w '%{http_code}-%header{x-app-version}\n' http://__SVC__/api/poll; done | sort | uniq -c
'@
$sh = $sh.Trim().Replace("__N__", "$N").Replace("__SVC__", $Svc)

$podName = "traffic-" + (Get-Random -Maximum 99999)
Write-Host "==> $N peticiones GET /api/poll a '$Svc' (namespace $Namespace)" -ForegroundColor Cyan
Write-Host "    [cantidad] [código HTTP]-[versión]" -ForegroundColor DarkGray

kubectl run $podName -n $Namespace --rm -i -q --restart=Never `
    --image=curlimages/curl --pod-running-timeout=2m `
    --command -- sh -c $sh
