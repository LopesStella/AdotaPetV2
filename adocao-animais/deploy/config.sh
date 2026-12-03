#!/usr/bin/env bash
# Configuração central do deploy. Edite PROJECT_ID antes de começar.
export PROJECT_ID="${PROJECT_ID:-SEU-PROJETO-GCP}"
export REGION="${REGION:-southamerica-east1}"      # São Paulo
export REPO="${REPO:-adotapet}"                     # repositório no Artifact Registry
export TAG="${TAG:-v1}"
export REGISTRY="${REGION}-docker.pkg.dev/${PROJECT_ID}/${REPO}"

# Conta de serviço usada pelos serviços do Cloud Run
export RUNTIME_SA_NAME="adotapet-runtime"
export RUNTIME_SA="${RUNTIME_SA_NAME}@${PROJECT_ID}.iam.gserviceaccount.com"

# true  = microsserviços privados (só a conta de serviço invoca, via ID token)
# false = microsserviços públicos (mais simples; use se algo der errado no IAM)
export PRIVATE_SERVICES="${PRIVATE_SERVICES:-true}"

# Instâncias mínimas. 1 = serviços sempre ligados (sem demora na 1ª
# requisição), ideal para a apresentação. Depois da nota, para economizar:
#   MIN_INSTANCES=0 bash deploy/02-deploy.sh
export MIN_INSTANCES="${MIN_INSTANCES:-1}"

# Nomes dos serviços no Cloud Run
export SVC_ANIMAIS="adotapet-animais"
export SVC_ADOCAO="adotapet-adocao"
export SVC_GATEWAY="adotapet-gateway"
export SVC_FRONTEND="adotapet-frontend"
export JOB_MIGRATE="adotapet-migrate"

# VMs antigas (Compute Engine) a serem removidas
export OLD_VMS="${OLD_VMS:-vm-adotai vm-adocao}"
