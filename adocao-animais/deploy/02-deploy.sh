#!/usr/bin/env bash
# Implanta toda a arquitetura no Cloud Run, na ordem das dependências:
#   1. Microsserviço de Animais (gRPC, HTTP/2)
#   2. Job de migração do banco (Cloud Run Job)
#   3. Microsserviço de Adoções (gRPC, HTTP/2) -> depende de Animais
#   4. API Gateway (HTTPS público)             -> depende de Animais e Adoções
#   5. Frontend (HTTPS público)                -> depende do Gateway
#   6. Atualiza CORS do Gateway com a URL do frontend
#
# Pré-requisitos: env/banco.yaml e env/gateway.yaml preenchidos.
set -euo pipefail
source "$(dirname "$0")/config.sh"
cd "$(dirname "$0")/.."

for f in env/banco.yaml env/gateway.yaml; do
  [[ -f "$f" ]] || { echo "ERRO: crie $f a partir de ${f%.yaml}.example.yaml"; exit 1; }
done

TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT

url_of() { gcloud run services describe "$1" --region "$REGION" --format='value(status.url)'; }

if [[ "$PRIVATE_SERVICES" == "true" ]]; then
  MS_AUTH="--no-allow-unauthenticated"
  GRPC_AUTH="id_token"
else
  MS_AUTH="--allow-unauthenticated"
  GRPC_AUTH="none"
fi

COMMON_FLAGS=(
  --region "$REGION"
  --service-account "$RUNTIME_SA"
  --port 8080
  --cpu 1
  --labels app=adotapet
  --quiet
)

grant_invoker() {
  [[ "$PRIVATE_SERVICES" == "true" ]] || return 0
  gcloud run services add-iam-policy-binding "$1" --region "$REGION" \
    --member="serviceAccount:${RUNTIME_SA}" --role="roles/run.invoker" --quiet >/dev/null
}

# ---------------------------------------------------------------- 1. Animais
cp env/banco.yaml "$TMP/animais.yaml"; echo >> "$TMP/animais.yaml"
cat >> "$TMP/animais.yaml" <<EOF
PROJECT_ID: "${PROJECT_ID}"
FAULT_RATE: "0"
EOF

echo ">> [1/6] Deploy ${SVC_ANIMAIS}"
gcloud run deploy "$SVC_ANIMAIS" \
  --image "${REGISTRY}/ms-animais:${TAG}" \
  --use-http2 \
  --concurrency 20 \
  --max-instances 2 \
  --timeout 60 \
  --memory 512Mi \
  --min-instances "$MIN_INSTANCES" \
  --env-vars-file "$TMP/animais.yaml" \
  $MS_AUTH "${COMMON_FLAGS[@]}"
grant_invoker "$SVC_ANIMAIS"
ANIMAIS_URL="$(url_of "$SVC_ANIMAIS")"

# ---------------------------------------------------------------- 2. Migrações
echo ">> [2/6] Migrações do banco (Cloud Run Job ${JOB_MIGRATE})"
gcloud run jobs deploy "$JOB_MIGRATE" \
  --image "${REGISTRY}/ms-animais:${TAG}" \
  --region "$REGION" \
  --service-account "$RUNTIME_SA" \
  --command python --args="-m,scripts.migrate" \
  --env-vars-file env/banco.yaml \
  --max-retries 1 \
  --task-timeout 300 \
  --quiet
gcloud run jobs execute "$JOB_MIGRATE" --region "$REGION" --wait

# ---------------------------------------------------------------- 3. Adoções
cp env/banco.yaml "$TMP/adocao.yaml"; echo >> "$TMP/adocao.yaml"
cat >> "$TMP/adocao.yaml" <<EOF
PROJECT_ID: "${PROJECT_ID}"
ANIMAIS_SERVICE_ADDR: "${ANIMAIS_URL}"
GRPC_AUTH: "${GRPC_AUTH}"
FAULT_RATE: "0"
EOF

echo ">> [3/6] Deploy ${SVC_ADOCAO}"
gcloud run deploy "$SVC_ADOCAO" \
  --image "${REGISTRY}/ms-adocao:${TAG}" \
  --use-http2 \
  --concurrency 20 \
  --max-instances 2 \
  --timeout 60 \
  --memory 512Mi \
  --min-instances "$MIN_INSTANCES" \
  --env-vars-file "$TMP/adocao.yaml" \
  $MS_AUTH "${COMMON_FLAGS[@]}"
grant_invoker "$SVC_ADOCAO"
ADOCAO_URL="$(url_of "$SVC_ADOCAO")"

# ---------------------------------------------------------------- 4. Gateway
build_gateway_env() {
  cp env/gateway.yaml "$TMP/gateway.yaml"; echo >> "$TMP/gateway.yaml"
  cat >> "$TMP/gateway.yaml" <<EOF
PROJECT_ID: "${PROJECT_ID}"
ANIMAIS_SERVICE_ADDR: "${ANIMAIS_URL}"
ADOCAO_SERVICE_ADDR: "${ADOCAO_URL}"
GRPC_AUTH: "${GRPC_AUTH}"
SERVE_FRONTEND: "false"
CORS_ORIGINS: "${1}"
EOF
}

build_gateway_env "*"
echo ">> [4/6] Deploy ${SVC_GATEWAY}"
# max-instances 1: o estado do circuit breaker e o cache de fallback ficam
# em memória; com uma única instância a demonstração é determinística
# (uma 2ª instância começaria com cache vazio e circuito fechado).
gcloud run deploy "$SVC_GATEWAY" \
  --image "${REGISTRY}/gateway:${TAG}" \
  --concurrency 80 \
  --max-instances "${GATEWAY_MAX_INSTANCES:-1}" \
  --timeout 60 \
  --memory 512Mi \
  --min-instances 1 \
  --env-vars-file "$TMP/gateway.yaml" \
  --allow-unauthenticated "${COMMON_FLAGS[@]}"
GATEWAY_URL="$(url_of "$SVC_GATEWAY")"

# ---------------------------------------------------------------- 5. Frontend
echo ">> [5/6] Deploy ${SVC_FRONTEND}"
gcloud run deploy "$SVC_FRONTEND" \
  --image "${REGISTRY}/frontend:${TAG}" \
  --concurrency 200 \
  --max-instances 2 \
  --memory 256Mi \
  --min-instances "$MIN_INSTANCES" \
  --set-env-vars "API_URL=${GATEWAY_URL}" \
  --allow-unauthenticated "${COMMON_FLAGS[@]}"
FRONTEND_URL="$(url_of "$SVC_FRONTEND")"

# ---------------------------------------------------------------- 6. CORS
echo ">> [6/6] Restringindo CORS do Gateway ao frontend"
build_gateway_env "${FRONTEND_URL}"
gcloud run services update "$SVC_GATEWAY" --region "$REGION" \
  --env-vars-file "$TMP/gateway.yaml" --quiet

# ---------------------------------------------------------------- Resumo
cat > deploy/urls.txt <<EOF
Frontend               ${FRONTEND_URL}
API Gateway            ${GATEWAY_URL}
API Gateway (Swagger)  ${GATEWAY_URL}/docs
Microsserviço Animais  ${ANIMAIS_URL}
Microsserviço Adoções  ${ADOCAO_URL}
EOF

echo
echo "================ URLs públicas HTTPS (Cloud Run) ================"
cat deploy/urls.txt
echo "================================================================="
echo "Teste: curl -s ${GATEWAY_URL}/health/dependencies | python3 -m json.tool"
