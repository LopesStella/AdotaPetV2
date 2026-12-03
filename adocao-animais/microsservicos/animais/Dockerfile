# syntax=docker/dockerfile:1.7
# ------------------------------------------------------------------
# Microsserviço de Animais (servidor gRPC + PostgreSQL)
# Build (a partir da pasta adocao-animais/):
#   docker build -f microsservicos/animais/Dockerfile -t ms-animais .
# A mesma imagem executa as migrações como Cloud Run Job:
#   python -m scripts.migrate
# ------------------------------------------------------------------

FROM python:3.12-slim AS builder

ENV PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

RUN python -m venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH"

COPY requirements/microsservico.txt /tmp/requirements.txt
RUN pip install --no-compile -r /tmp/requirements.txt

FROM python:3.12-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PATH="/opt/venv/bin:$PATH" \
    PORT=8080

RUN useradd --uid 10001 --no-create-home --shell /usr/sbin/nologin app

WORKDIR /app

COPY --from=builder /opt/venv /opt/venv
COPY proto/ ./proto/
COPY common/ ./common/
COPY microsservicos/__init__.py ./microsservicos/__init__.py
COPY microsservicos/animais/ ./microsservicos/animais/
COPY db/ ./db/
COPY scripts/__init__.py scripts/migrate.py ./scripts/

USER app
EXPOSE 8080

CMD ["python", "-m", "microsservicos.animais.servidor"]
