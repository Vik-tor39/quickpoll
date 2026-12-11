"""QuickPoll: encuesta en vivo con votos guardados en Redis.

Todas las versiones (v1, v2, v3-bug) comparten el mismo Redis, por lo que un
despliegue progresivo o un rollback no pierden votos.
"""

import os
from pathlib import Path

import redis
from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles

# --- Configuración -----------------------------------------------------------
# APP_VERSION y SIMULATE_BUG se fijan en el build de la imagen (build args), así
# cada versión es una imagen distinta. El resto llega por ConfigMap en Kubernetes.
APP_VERSION = os.getenv("APP_VERSION", "dev")
SIMULATE_BUG = os.getenv("SIMULATE_BUG", "false").lower() == "true"
REDIS_HOST = os.getenv("REDIS_HOST", "localhost")
REDIS_PORT = int(os.getenv("REDIS_PORT", "6379"))
POLL_QUESTION = os.getenv("POLL_QUESTION", "¿Qué herramienta de CD prefieres?")
POLL_OPTIONS = [
    opcion.strip()
    for opcion in os.getenv("POLL_OPTIONS", "Argo CD,Flux,Jenkins,GitHub Actions").split(",")
    if opcion.strip()
]

# Hash de Redis donde cada campo es una opción y su valor el número de votos.
VOTES_KEY = "quickpoll:votes"

STATIC_DIR = Path(__file__).parent / "static"

# El cliente de redis-py no abre la conexión hasta el primer comando, así que la
# app arranca aunque Redis aún no esté disponible (la readiness lo detectará).
_redis_client = redis.Redis(
    host=REDIS_HOST,
    port=REDIS_PORT,
    decode_responses=True,
    socket_connect_timeout=2,
    socket_timeout=2,
)


def get_redis() -> redis.Redis:
    """Dependencia de FastAPI: en los tests se reemplaza por fakeredis."""
    return _redis_client


app = FastAPI(title="QuickPoll", version=APP_VERSION)


@app.middleware("http")
async def add_version_header(request: Request, call_next):
    """Añade X-App-Version a TODAS las respuestas.

    Gracias a este header, scripts/traffic.ps1 puede contar qué versión atendió
    cada petición durante el canary.
    """
    response = await call_next(request)
    response.headers["X-App-Version"] = APP_VERSION
    return response


def check_bug() -> None:
    """Falla simulada de v3-bug: solo afecta a la lógica de negocio (/api/*).

    Las probes (/healthz, /readyz) siguen respondiendo 200, por lo que Kubernetes
    considera sanos los pods. Así se demuestra que hace falta validar el canary.
    """
    if SIMULATE_BUG:
        raise HTTPException(status_code=500, detail="Error simulado (SIMULATE_BUG=true)")


def read_poll(r: redis.Redis) -> dict:
    """Arma la encuesta con el conteo actual de votos de cada opción."""
    try:
        votes = r.hgetall(VOTES_KEY)
    except redis.RedisError:
        raise HTTPException(status_code=503, detail="Redis no disponible")
    return {
        "question": POLL_QUESTION,
        "options": [{"name": opcion, "votes": int(votes.get(opcion, 0))} for opcion in POLL_OPTIONS],
    }


# --- Interfaz web --------------------------------------------------------------

def read_static(name: str) -> str:
    return (STATIC_DIR / name).read_text(encoding="utf-8")


@app.get("/", response_class=HTMLResponse)
def index():
    # Se inyecta la versión en el HTML para que el badge y el tema la muestren
    # sin depender de que /api/poll funcione (en v3-bug falla).
    #
    # CSS y JS van incrustados en la misma respuesta: durante un canary no hay
    # sesiones fijas y cada petición puede ir a un pod distinto; si se cargaran
    # por separado, una página v2 podría recibir el CSS de un pod v1.
    theme = "theme-bug" if SIMULATE_BUG else ""
    return (
        read_static("index.html")
        .replace("__STYLES__", read_static("styles.css"))
        .replace("__SCRIPT__", read_static("app.js"))
        .replace("__APP_VERSION__", APP_VERSION)
        .replace("__THEME__", theme)
    )


# Se mantiene /static para las páginas de v1 que aún piden /static/*.css y .js
# mientras conviven ambas versiones.
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


# --- API -----------------------------------------------------------------------

@app.get("/api/poll")
def get_poll(r: redis.Redis = Depends(get_redis)):
    check_bug()
    return read_poll(r)


@app.post("/api/vote")
def vote(option: str, r: redis.Redis = Depends(get_redis)):
    """Registra un voto. La opción llega por query: /api/vote?option=Flux"""
    check_bug()
    if option not in POLL_OPTIONS:
        raise HTTPException(status_code=400, detail=f"Opción inválida: {option}")
    try:
        r.hincrby(VOTES_KEY, option, 1)
    except redis.RedisError:
        raise HTTPException(status_code=503, detail="Redis no disponible")
    return read_poll(r)


# --- Operación -------------------------------------------------------------------

@app.get("/version", response_class=PlainTextResponse)
def version():
    return APP_VERSION


@app.get("/healthz", response_class=PlainTextResponse)
def healthz():
    """Liveness: solo indica que el proceso vive. NO consulta Redis, para que una
    caída de Redis no provoque reinicios en cadena de los pods."""
    return "ok"


@app.get("/readyz", response_class=PlainTextResponse)
def readyz(r: redis.Redis = Depends(get_redis)):
    """Readiness: el pod recibe tráfico solo si puede hablar con Redis."""
    try:
        r.ping()
    except redis.RedisError:
        raise HTTPException(status_code=503, detail="Redis no disponible")
    return "ready"
