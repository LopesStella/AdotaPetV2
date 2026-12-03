# syntax=docker/dockerfile:1.7
# ------------------------------------------------------------------
# Frontend estático (HTML/CSS/JS) servido por nginx sem root.
# Build (a partir da pasta adocao-animais/):
#   docker build -f frontend/Dockerfile -t frontend .
# Variável de ambiente no Cloud Run:
#   API_URL=https://gateway-xxxx.a.run.app
# ------------------------------------------------------------------

# ---------- Estágio 1: prepara os arquivos estáticos ----------
FROM alpine:3.20 AS assets
WORKDIR /site
COPY frontend/index.html frontend/style.css frontend/app.js ./
# Pré-compacta os arquivos (nginx serve o .gz direto com gzip_static)
RUN for f in *.html *.css *.js; do gzip -9 -k "$f"; done

# ---------- Estágio 2: nginx não-root (porta 8080) ----------
FROM nginxinc/nginx-unprivileged:1.27-alpine AS runtime

ENV PORT=8080 \
    API_URL=""

# O entrypoint oficial do nginx roda envsubst em /etc/nginx/templates/*.template
# e grava o resultado em /etc/nginx/conf.d/ ao iniciar o contêiner.
COPY frontend/nginx/default.conf.template /etc/nginx/templates/default.conf.template
COPY --from=assets /site/ /usr/share/nginx/html/

EXPOSE 8080
