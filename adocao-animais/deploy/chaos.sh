#!/usr/bin/env bash
# Simulação de falhas para a demonstração de tolerância a falhas.
# A taxa de falha é uma variável de ambiente do serviço (também pode ser
# alterada pelo console: Cloud Run > serviço > Editar e implantar nova revisão
# > Variáveis e secrets > FAULT_RATE).
#
#   ./deploy/chaos.sh animais 0.5   # 50% de falhas -> retries mascaram o erro
#   ./deploy/chaos.sh animais 1     # serviço "fora do ar" -> circuit breaker + fallback
#   ./deploy/chaos.sh animais 0     # recuperação -> circuito fecha sozinho
#   ./deploy/chaos.sh animais down  # queda real: bloqueia o tráfego externo (ingress interno)
#   ./deploy/chaos.sh animais up    # restaura o ingress
set -euo pipefail
source "$(dirname "$0")/config.sh"

case "${1:-}" in
  animais) SVC="$SVC_ANIMAIS" ;;
  adocao)  SVC="$SVC_ADOCAO" ;;
  *) echo "uso: $0 animais|adocao <0..1|down|up>"; exit 1 ;;
esac
VALUE="${2:?informe a taxa (0..1), down ou up}"

case "$VALUE" in
  down)
    echo ">> Derrubando ${SVC} (ingress=internal: Gateway não alcança mais o serviço)"
    gcloud run services update "$SVC" --region "$REGION" --ingress internal --quiet ;;
  up)
    echo ">> Restaurando ${SVC} (ingress=all)"
    gcloud run services update "$SVC" --region "$REGION" --ingress all --quiet ;;
  *)
    echo ">> ${SVC}: FAULT_RATE=${VALUE} (nova revisão em ~15s)"
    gcloud run services update "$SVC" --region "$REGION" \
      --update-env-vars "FAULT_RATE=${VALUE}" --quiet ;;
esac
