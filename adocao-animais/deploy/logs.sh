#!/usr/bin/env bash
# Consultas prontas ao Cloud Logging (as mesmas podem ser coladas no
# Explorador de registros do console).
#   ./deploy/logs.sh retries     -> tentativas automáticas (retry)
#   ./deploy/logs.sh circuito    -> mudanças de estado do circuit breaker
#   ./deploy/logs.sh fallback    -> respostas servidas do cache
#   ./deploy/logs.sh falhas      -> falhas injetadas nos microsserviços
#   ./deploy/logs.sh requisicoes -> requisições HTTP do Gateway
set -euo pipefail
source "$(dirname "$0")/config.sh"

BASE='resource.type="cloud_run_revision" AND resource.labels.service_name:"adotapet"'
case "${1:-retries}" in
  retries)     F='jsonPayload.event=("grpc_retry" OR "grpc_recovered" OR "grpc_failure")' ;;
  circuito)    F='jsonPayload.event="circuit_state_change"' ;;
  fallback)    F='jsonPayload.event="fallback_cache"' ;;
  falhas)      F='jsonPayload.event="fault_injected"' ;;
  requisicoes) F='jsonPayload.event="http_request"' ;;
  *) F="$1" ;;
esac

gcloud logging read "${BASE} AND ${F}" --freshness=30m --limit=30 \
  --format='table(timestamp.date("%H:%M:%S"),resource.labels.service_name,severity,jsonPayload.message)'
