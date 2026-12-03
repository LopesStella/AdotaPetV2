#!/usr/bin/env bash
# Prepara o projeto GCP: APIs, Artifact Registry e conta de serviço.
set -euo pipefail
source "$(dirname "$0")/config.sh"

gcloud config set project "$PROJECT_ID"
gcloud config set run/region "$REGION"

echo ">> Habilitando APIs..."
gcloud services enable \
  run.googleapis.com \
  artifactregistry.googleapis.com \
  cloudbuild.googleapis.com \
  logging.googleapis.com \
  iam.googleapis.com \
  compute.googleapis.com

echo ">> Criando repositório Docker no Artifact Registry ($REPO)..."
gcloud artifacts repositories describe "$REPO" --location "$REGION" >/dev/null 2>&1 || \
  gcloud artifacts repositories create "$REPO" \
    --repository-format=docker \
    --location="$REGION" \
    --description="Imagens do AdotaPet"

echo ">> Criando conta de serviço de execução ($RUNTIME_SA)..."
gcloud iam service-accounts describe "$RUNTIME_SA" >/dev/null 2>&1 || \
  gcloud iam service-accounts create "$RUNTIME_SA_NAME" \
    --display-name="AdotaPet - Cloud Run runtime"

# Permite gravar logs (o Cloud Run já faz isso, mas deixamos explícito)
gcloud projects add-iam-policy-binding "$PROJECT_ID" \
  --member="serviceAccount:${RUNTIME_SA}" \
  --role="roles/logging.logWriter" --condition=None >/dev/null

echo ">> Pronto. Próximo passo: deploy/01-build-push.sh"
