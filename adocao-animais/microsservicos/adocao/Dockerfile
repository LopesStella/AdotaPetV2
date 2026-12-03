# syntax=docker/dockerfile:1.7
# ------------------------------------------------------------------
# Microsserviço de Adoções (servidor gRPC + cliente gRPC de Animais)
# Build (a partir da pasta adocao-animais/):
#   docker build -f microsservicos/adocao/Dockerfile -t ms-adocao .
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
COPY microsservicos/adocao/ ./microsservicos/adocao/

USER app
EXPOSE 8080

CMD ["python", "-m", "microsservicos.adocao.servidor"]
