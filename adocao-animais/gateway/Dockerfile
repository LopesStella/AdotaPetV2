# syntax=docker/dockerfile:1.7
# ------------------------------------------------------------------
# API Gateway (FastAPI + cliente gRPC)
# Build (a partir da pasta adocao-animais/):
#   docker build -f gateway/Dockerfile -t gateway .
# ------------------------------------------------------------------

# ---------- Estágio 1: instala dependências num virtualenv ----------
FROM python:3.12-slim AS builder

ENV PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

RUN python -m venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH"

# Copia só o requirements primeiro: a camada fica em cache enquanto
# as dependências não mudarem.
COPY requirements/gateway.txt /tmp/requirements.txt
RUN pip install --no-compile -r /tmp/requirements.txt

# ---------- Estágio 2: imagem final mínima ----------
FROM python:3.12-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PATH="/opt/venv/bin:$PATH" \
    PORT=8080 \
    SERVE_FRONTEND=false

# Usuário sem privilégios
RUN useradd --uid 10001 --no-create-home --shell /usr/sbin/nologin app

WORKDIR /app

COPY --from=builder /opt/venv /opt/venv
COPY proto/ ./proto/
COPY common/ ./common/
COPY gateway/ ./gateway/

USER app
EXPOSE 8080

# O Cloud Run define PORT; uvicorn sobe em 0.0.0.0:$PORT.
# Logs de acesso do uvicorn desligados: o middleware gera logs JSON.
CMD ["sh", "-c", "exec uvicorn gateway.main:app --host 0.0.0.0 --port ${PORT} --no-access-log --proxy-headers --forwarded-allow-ips='*'"]
