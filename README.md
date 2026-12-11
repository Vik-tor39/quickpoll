# QuickPoll + Argo Rollouts

Despliegue progresivo en Kubernetes con **Argo Rollouts**, usando las estrategias
**Canary** y **Blue-Green**. Se liberan versiones nuevas sin afectar de golpe a
los usuarios y se demuestra un **rollback** ante un problema simulado.

La aplicación que se despliega es **QuickPoll**, una encuesta en vivo (FastAPI +
Redis). Es solo el vehículo de la demostración. Todas las versiones guardan los
votos en el mismo Redis, así que los cambios de versión y los rollbacks no
pierden datos.

> Proyecto académico: Ingeniería de Software, UDLA.

---

## Contenido

- [Versiones de la aplicación](#versiones-de-la-aplicación)
- [Arquitectura](#arquitectura)
- [Estrategia Canary](#estrategia-canary)
- [Estrategia Blue-Green](#estrategia-blue-green)
- [Condiciones de la tarea y dónde se cumplen](#condiciones-de-la-tarea-y-dónde-se-cumplen)
- [Requisitos](#requisitos)
- [Cómo desplegar](#cómo-desplegar)
- [Demostración paso a paso](#demostración-paso-a-paso)
- [Comandos de referencia](#comandos-de-referencia)
- [Estructura del repositorio](#estructura-del-repositorio)
- [Problemas encontrados y soluciones](#problemas-encontrados-y-soluciones)

---

## Versiones de la aplicación

Cada versión es una **imagen distinta** en Docker Hub (`byc12/quickpoll`). La
versión y el bug simulado se fijan con *build args* del Dockerfile, no con
configuración de Kubernetes.

| Imagen | Código fuente | Qué cambia | Aspecto |
|--------|---------------|------------|---------|
| `byc12/quickpoll:v1` | tag `v1.0.0` | Votar y ver los conteos en lista | Tema **azul**, badge `v1` |
| `byc12/quickpoll:v2` | tag `v2.0.0` | + gráfico de barras CSS, porcentajes, total y "¡Gracias por votar!" | Tema **verde**, badge `v2` |
| `byc12/quickpoll:v3-bug` | tag `v2.0.0` + `SIMULATE_BUG=true` | `/api/poll` y `/api/vote` responden **HTTP 500** | Tema **rojo**, badge `v3-bug` |

**Por qué el bug pasa las probes:** `/healthz` (liveness) y `/readyz` (readiness)
siguen respondiendo 200 en v3-bug. Kubernetes ve los pods sanos aunque la lógica
de negocio falle. Así se muestra que los health checks no detectan errores
funcionales y que hace falta validar cada etapa a mano.

Todas las respuestas incluyen el header `X-App-Version`. `scripts/traffic.ps1` lo
usa para contar qué versión atendió cada petición.

---

## Arquitectura

```mermaid
flowchart LR
    U([Usuarios]) -->|NodePort 30090| SC[Service<br/>quickpoll-canary]
    U -->|NodePort 30081| BA[Service<br/>quickpoll-bg-active]
    QA([Validación]) -->|ClusterIP| SP[Service<br/>quickpoll-canary-preview]
    QA -->|NodePort 30082| BP[Service<br/>quickpoll-bg-preview]

    subgraph ns [Namespace quickpoll]
        subgraph canary [Rollout quickpoll-canary · 5 réplicas]
            CS[Pods estables]
            CC[Pods canary]
        end
        subgraph bg [Rollout quickpoll-bluegreen · 3 réplicas]
            BB[Pods active]
            BG[Pods preview]
        end
        SC --> CS & CC
        SS[Service<br/>quickpoll-canary-stable] --> CS
        SP --> CC
        BA --> BB
        BP --> BG
        CS & CC & BB & BG --> R[(Redis<br/>Deployment + ClusterIP)]
        CM[/ConfigMap<br/>quickpoll-config/] -.-> canary & bg
    end

    AR{{Controlador Argo Rollouts<br/>namespace argo-rollouts}} -.->|gestiona ReplicaSets y<br/>selectores de los Services| canary & bg
```

- **Controlador de Argo Rollouts** (namespace `argo-rollouts`): vigila los
  recursos `Rollout`, crea los ReplicaSets de cada versión y modifica los
  selectores de los Services añadiendo `rollouts-pod-template-hash`.
- **Plugin `kubectl argo rollouts`**: el cliente con el que se dan las órdenes
  (`set image`, `promote`, `abort`, `undo`) y se observa el estado.
- **Redis**: un `Deployment` normal. La condición de usar `Rollout` aplica a la
  app, no a la base de datos.
- **Namespace `quickpoll`**: agrupa todo lo de la tarea. Las dos estrategias se
  distinguen por el label `strategy: canary | bluegreen`, así sus Services no se
  mezclan.

---

## Estrategia Canary

Archivo: [`k8s/canary/rollout.yaml`](k8s/canary/rollout.yaml)

```yaml
strategy:
  canary:
    stableService: quickpoll-canary-stable
    canaryService: quickpoll-canary-preview
    steps:
      - setWeight: 20
      - pause: {}                # promoción manual
      - setWeight: 40
      - pause: {duration: 3m}    # validación manual con tiempo
      - setWeight: 60
      - pause: {duration: 3m}
      - setWeight: 80
      - pause: {}                # promoción manual final
```

- **5 réplicas**: sin service mesh, Argo reparte el tráfico por número de pods.
  Cada 20 % equivale exactamente a 1 pod.
- **Tres Services**:
  - `quickpoll-canary` (usuarios): mezcla las versiones según el peso.
  - `-stable`: solo la versión estable.
  - `-preview`: solo la versión nueva, para validarla aislada.
- **`pause: {}`**: el Rollout espera indefinidamente un `promote`.
  **`pause: {duration: 3m}`**: da 3 minutos para validar; si no hay `abort`, avanza solo.
- **`revisionHistoryLimit: 5`**: conserva las revisiones antiguas para `undo`.

## Estrategia Blue-Green

Archivo: [`k8s/bluegreen/rollout.yaml`](k8s/bluegreen/rollout.yaml)

```yaml
strategy:
  blueGreen:
    activeService: quickpoll-bg-active     # NodePort 30081
    previewService: quickpoll-bg-preview   # NodePort 30082
    autoPromotionEnabled: false
    scaleDownDelaySeconds: 120
```

- La versión nueva se levanta **completa** (3 pods) junto a la actual. Solo
  recibe tráfico por `preview`.
- **`autoPromotionEnabled: false`**: el cambio a `active` exige un `promote`
  manual. Esto vale también para los rollbacks hechos con `undo`.
- **`scaleDownDelaySeconds: 120`**: tras promover, la versión anterior sigue viva
  2 minutos como red de seguridad.

### Canary frente a Blue-Green (observado en la demostración)

| | Canary | Blue-Green |
|---|---|---|
| Exposición de la versión nueva | Gradual: 20 → 40 → 60 → 80 → 100 % | Ninguna hasta el `promote`; luego 100 % de golpe |
| Usuarios afectados por v3-bug | ≈ 20 % recibió errores 500 | **0**: el bug solo se vio por preview |
| Pods durante el despliegue | Los mismos 5 (se reemplazan uno a uno) | El doble: 3 + 3 |
| Validación | Con tráfico real parcial y por `-preview` | Por `preview`, sin tráfico de usuarios |
| Rollback | `abort` / `undo` | `abort` / `undo` + `promote` |

---

## Condiciones de la tarea y dónde se cumplen

| # | Condición | Implementación | Evidencia en la demostración |
|---|-----------|----------------|------------------------------|
| C1 | Usar `Rollout` en lugar de `Deployment` | `kind: Rollout` en `k8s/canary/rollout.yaml` y `k8s/bluegreen/rollout.yaml` | `kubectl argo rollouts get rollout ...` en estado `Healthy` |
| C2 | Canary con incrementos de 20 % | `setWeight: 20, 40, 60, 80` | `traffic.ps1` en cada etapa: ≈ 80/20, 60/40, 40/60, 20/80, 0/100 |
| C3 | Pausas entre etapas | Un `pause` después de cada `setWeight` | Estado `Paused` / `CanaryPauseStep` en cada etapa |
| C4 | Duración de pausa para validar | `pause: {duration: 3m}` al 40 % y 60 % | Avance automático tras 3 min; cuenta regresiva en el dashboard; edades de los pods escalonadas ≈ 3 min |
| C5 | Imágenes diferenciadas v1 y v2 | `byc12/quickpoll:v1`, `:v2` (y `:v3-bug`) | Tags en Docker Hub; UI azul (v1) frente a verde (v2) |
| C6 | Promoción manual | `pause: {}` al 20 % y 80 %; `autoPromotionEnabled: false` | `kubectl argo rollouts promote` desbloquea cada pausa manual y el cambio blue-green |
| C7 | Demostrar rollback | Despliegue de `v3-bug` | Canary: `abort` → `Degraded` → `set image v2`; `undo --to-revision`. Blue-Green: `abort`; `undo --to-revision=1` + `promote` |

---

## Requisitos

- Windows con **Windows PowerShell 5.1** (los scripts son `.ps1`).
- Docker Desktop, **minikube** (driver docker) y `kubectl`.
- Plugin **`kubectl argo rollouts`**.
- Opcional, para desarrollo local: Python 3.12 y `docker compose`.

---

## Cómo desplegar

### 1. Clúster y Argo Rollouts

```powershell
minikube start --driver=docker --cpus=2 --memory=4096

kubectl create namespace argo-rollouts
# --server-side: las CRDs de Argo Rollouts superan el límite de 256 KB de la
# anotación que crea "kubectl apply" normal (error "metadata.annotations: Too long").
kubectl apply --server-side -n argo-rollouts `
  -f https://github.com/argoproj/argo-rollouts/releases/latest/download/install.yaml
kubectl get pods -n argo-rollouts
```

### 2. Plugin `kubectl argo rollouts` (Windows)

```powershell
New-Item -ItemType Directory -Force "$env:USERPROFILE\bin" | Out-Null
Invoke-WebRequest `
  -Uri "https://github.com/argoproj/argo-rollouts/releases/latest/download/kubectl-argo-rollouts-windows-amd64" `
  -OutFile "$env:USERPROFILE\bin\kubectl-argo-rollouts.exe"
[Environment]::SetEnvironmentVariable("Path", [Environment]::GetEnvironmentVariable("Path","User") + ";$env:USERPROFILE\bin", "User")
$env:Path += ";$env:USERPROFILE\bin"
kubectl argo rollouts version
```

### 3. Aplicación

```powershell
kubectl apply -f k8s/namespace.yaml
kubectl apply -f k8s/configmap.yaml -f k8s/redis.yaml
kubectl apply -f k8s/canary/services.yaml -f k8s/canary/rollout.yaml
kubectl apply -f k8s/bluegreen/services.yaml -f k8s/bluegreen/rollout.yaml

kubectl argo rollouts list rollouts -n quickpoll
```

Los dos Rollouts arrancan en **v1**. Las versiones siguientes se despliegan con
`set image`, no editando los YAML.

### 4. Acceso

```powershell
minikube service quickpoll-canary -n quickpoll        # usuarios canary (30090)
minikube service quickpoll-bg-active -n quickpoll     # usuarios blue-green (30081)
minikube service quickpoll-bg-preview -n quickpoll    # preview blue-green (30082)
kubectl argo rollouts dashboard                       # http://localhost:3100
```

Con el driver docker en Windows, `minikube service` abre un túnel. La terminal
tiene que quedar abierta mientras se use.

---

## Demostración paso a paso

Usa dos terminales: una con `--watch` y otra para los comandos.

### Canary: v1 → v2

```powershell
# Terminal 1
kubectl argo rollouts get rollout quickpoll-canary -n quickpoll --watch

# Terminal 2
kubectl argo rollouts set image quickpoll-canary quickpoll=byc12/quickpoll:v2 -n quickpoll
.\scripts\traffic.ps1 -N 100                                   # ≈ 80 200-v1 / 20 200-v2
kubectl port-forward svc/quickpoll-canary-preview 8080:80 -n quickpoll   # validar v2 aislada
kubectl argo rollouts promote quickpoll-canary -n quickpoll    # 40 % → 3 min → 60 % → 3 min → 80 %
.\scripts\traffic.ps1 -N 100                                   # medir en cada etapa
kubectl argo rollouts promote quickpoll-canary -n quickpoll    # 100 %
```

### Canary: problema simulado y rollback

```powershell
kubectl argo rollouts set image quickpoll-canary quickpoll=byc12/quickpoll:v3-bug -n quickpoll
.\scripts\traffic.ps1 -N 100                       # ≈ 20 500-v3-bug, aunque los pods están Ready
kubectl argo rollouts abort quickpoll-canary -n quickpoll                                    # tráfico a v2 → Degraded
kubectl argo rollouts set image quickpoll-canary quickpoll=byc12/quickpoll:v2 -n quickpoll   # → Healthy

# Alternativa con el historial de revisiones:
kubectl argo rollouts set image quickpoll-canary quickpoll=byc12/quickpoll:v3-bug -n quickpoll
kubectl argo rollouts undo quickpoll-canary --to-revision=<revisión de v2> -n quickpoll       # → Healthy directo
```

### Blue-Green

```powershell
kubectl argo rollouts get rollout quickpoll-bluegreen -n quickpoll --watch

kubectl argo rollouts set image quickpoll-bluegreen quickpoll=byc12/quickpoll:v2 -n quickpoll
.\scripts\traffic.ps1 -Svc quickpoll-bg-active  -N 50     # 50 200-v1
.\scripts\traffic.ps1 -Svc quickpoll-bg-preview -N 50     # 50 200-v2
kubectl argo rollouts promote quickpoll-bluegreen -n quickpoll

kubectl argo rollouts set image quickpoll-bluegreen quickpoll=byc12/quickpoll:v3-bug -n quickpoll
.\scripts\traffic.ps1 -Svc quickpoll-bg-preview -N 50     # 50 500-v3-bug (active intacto)
kubectl argo rollouts abort quickpoll-bluegreen -n quickpoll
kubectl argo rollouts set image quickpoll-bluegreen quickpoll=byc12/quickpoll:v2 -n quickpoll

kubectl argo rollouts undo quickpoll-bluegreen --to-revision=<revisión de v1> -n quickpoll   # v1 en preview
kubectl argo rollouts promote quickpoll-bluegreen -n quickpoll
```

---

## Comandos de referencia

| Acción | Comando |
|--------|---------|
| Ver estado (árbol de revisiones) | `kubectl argo rollouts get rollout <nombre> -n quickpoll [--watch]` |
| Listar Rollouts | `kubectl argo rollouts list rollouts -n quickpoll` |
| Desplegar otra versión | `kubectl argo rollouts set image <nombre> quickpoll=byc12/quickpoll:<tag> -n quickpoll` |
| Avanzar una pausa / promover | `kubectl argo rollouts promote <nombre> -n quickpoll` |
| Abortar (volver a estable) | `kubectl argo rollouts abort <nombre> -n quickpoll` |
| Rollback a una revisión | `kubectl argo rollouts undo <nombre> --to-revision=<N> -n quickpoll` |
| Dashboard | `kubectl argo rollouts dashboard` → http://localhost:3100 |
| Medir reparto de tráfico | `.\scripts\traffic.ps1 [-Svc <service>] [-N <peticiones>]` |
| Construir y publicar imagen | `.\scripts\build-push.ps1 -Version v1\|v2\|v3-bug [-SkipPush]` |
| Selectores de los Services | `kubectl get svc -n quickpoll -o wide` |
| Votos en Redis | `kubectl exec -n quickpoll deploy/redis -- redis-cli HGETALL quickpoll:votes` |

Historial de revisiones con su imagen:

```powershell
kubectl get rs -n quickpoll -l strategy=canary `
  -o custom-columns='REVISION:.metadata.annotations.rollout\.argoproj\.io/revision,IMAGEN:.spec.template.spec.containers[0].image,PODS:.spec.replicas' `
  --sort-by='.metadata.annotations.rollout\.argoproj\.io/revision'
```

### `scripts/traffic.ps1`

Lanza un pod temporal `curlimages/curl` **dentro del clúster**, hace N peticiones
`GET /api/poll` al Service indicado y agrupa las respuestas por
`código HTTP-versión`:

```
==> 100 peticiones GET /api/poll a 'quickpoll-canary' (namespace quickpoll)
     80 200-v1
     20 200-v2
```

No usa `kubectl port-forward` porque este se conecta a un solo pod y no
mostraría el reparto real que hace el Service.

### Limpieza

```powershell
kubectl delete namespace quickpoll        # borra la app, Redis y los Rollouts
```

---

## Estructura del repositorio

```
quickpoll/
├── README.md
├── docker-compose.yml          # Prueba local: app + Redis
├── app/
│   ├── Dockerfile              # python:3.12-slim, usuario no root, build args
│   ├── main.py                 # API FastAPI
│   ├── requirements.txt
│   ├── requirements-dev.txt    # pytest, fakeredis, httpx
│   ├── static/                 # index.html, styles.css, app.js (sin CDNs)
│   └── tests/
├── k8s/
│   ├── namespace.yaml
│   ├── configmap.yaml
│   ├── redis.yaml              # Deployment + Service ClusterIP
│   ├── canary/
│   │   ├── rollout.yaml        # Rollout canary (5 réplicas, 8 pasos)
│   │   └── services.yaml       # usuarios (30090), stable, preview
│   └── bluegreen/
│       ├── rollout.yaml        # Rollout blue-green (3 réplicas)
│       └── services.yaml       # active (30081), preview (30082)
└── scripts/
    ├── build-push.ps1          # Construye y publica una versión
    └── traffic.ps1             # Mide versiones y errores desde dentro del clúster
```

### Desarrollo local (opcional)

```powershell
cd app
python -m venv ..\.venv
..\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
..\.venv\Scripts\python.exe -m pytest
cd ..
docker compose up --build        # http://localhost:8000
```

---

## Problemas encontrados y soluciones

| Problema | Causa | Solución |
|----------|-------|----------|
| `metadata.annotations: Too long` al instalar Argo Rollouts | `kubectl apply` normal guarda todo el manifiesto en una anotación, y las CRDs superan 256 KB | `kubectl apply --server-side` |
| NodePort 30080 ya asignado | Otro servicio del clúster usaba ese puerto | El Service de usuarios canary usa **30090** |
| Mezcla de CSS/JS entre versiones durante el canary | Sin sesiones fijas, cada petición (HTML, CSS, JS) puede ir a un pod distinto | Desde v2, CSS y JS van incrustados en el HTML; la API mantiene el mismo formato en todas las versiones |
| `Degraded` tras `abort` | `abort` detiene el despliegue pero el spec sigue pidiendo la versión nueva | `set image` a la versión estable, o usar `undo` |
| El YAML del canary dice v1 pero el clúster corre otra versión | `set image` cambia el clúster, no el archivo | No volver a aplicar `k8s/canary/rollout.yaml` si ya corre otra versión; el manifiesto es el punto de partida |
| Acentos mal mostrados en PowerShell 5.1 | Lee los `.ps1` sin BOM como ANSI y decodifica JSON sin charset como ISO-8859-1 | Scripts guardados en UTF-8 con BOM; en el navegador los datos se ven bien |
