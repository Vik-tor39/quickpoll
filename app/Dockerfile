# Imagen de QuickPoll. Cada versión (v1, v2, v3-bug) es una imagen distinta:
# la versión y el bug simulado se "hornean" con build args, no se configuran
# en Kubernetes. Así Argo Rollouts despliega versiones realmente diferenciadas (C5).
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

# Dependencias primero: esta capa se reutiliza mientras requirements.txt no cambie.
COPY requirements.txt .
RUN pip install --no-cache-dir --disable-pip-version-check -r requirements.txt

COPY main.py .
COPY static/ static/

# Usuario sin privilegios: el contenedor no corre como root.
RUN useradd --uid 10001 --no-create-home --shell /usr/sbin/nologin appuser
USER 10001

# Los build args van al final para que cambiar de versión no invalide las capas
# anteriores (el build de v2 / v3-bug reutiliza la caché de dependencias).
ARG APP_VERSION=dev
ARG SIMULATE_BUG=false
ENV APP_VERSION=${APP_VERSION} \
    SIMULATE_BUG=${SIMULATE_BUG}
LABEL org.opencontainers.image.title="quickpoll" \
      org.opencontainers.image.version="${APP_VERSION}"

EXPOSE 8000
CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000"]
