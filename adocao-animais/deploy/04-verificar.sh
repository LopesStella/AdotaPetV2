#!/usr/bin/env bash
# Evidências para a apresentação: sem VMs, serviços no Cloud Run, saúde.
set -euo pipefail
source "$(dirname "$0")/config.sh"

echo "=== 1. VMs no Compute Engine (esperado: nenhuma) ==="
gcloud compute instances list 2>&1 || true
echo
echo "=== 2. Serviços gerenciados no Cloud Run ==="
gcloud run services list --region "$REGION" \
  --format="table(metadata.name,status.url,status.conditions[0].status:label=READY)"
echo
echo "=== 3. Imagens no Artifact Registry ==="
gcloud artifacts docker images list "$REGISTRY" --include-tags --format="table(package.basename(),tags)"
echo
GATEWAY_URL="$(gcloud run services describe "$SVC_GATEWAY" --region "$REGION" --format='value(status.url)')"
echo "=== 4. Saúde dos serviços (${GATEWAY_URL}/health/dependencies) ==="
curl -s "${GATEWAY_URL}/health/dependencies" | python3 -m json.tool
