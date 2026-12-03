#!/usr/bin/env bash
# Gera as 4 imagens e publica no Artifact Registry.
#   ./deploy/01-build-push.sh          -> usa o Cloud Build (não precisa de Docker local)
#   ./deploy/01-build-push.sh --local  -> usa o Docker da sua máquina
set -euo pipefail
source "$(dirname "$0")/config.sh"
cd "$(dirname "$0")/.."   # pasta adocao-animais (contexto de build)

if [[ "${1:-}" == "--local" ]]; then
  gcloud auth configure-docker "${REGION}-docker.pkg.dev" --quiet
  declare -A DOCKERFILES=(
    [gateway]=gateway/Dockerfile
    [ms-animais]=microsservicos/animais/Dockerfile
    [ms-adocao]=microsservicos/adocao/Dockerfile
    [frontend]=frontend/Dockerfile
  )
  for img in "${!DOCKERFILES[@]}"; do
    echo ">> Build $img"
    docker build --platform linux/amd64 -f "${DOCKERFILES[$img]}" -t "${REGISTRY}/${img}:${TAG}" .
    docker push "${REGISTRY}/${img}:${TAG}"
  done
else
  gcloud builds submit --config cloudbuild.yaml \
    --substitutions="_REGION=${REGION},_REPO=${REPO},_TAG=${TAG}" .
fi

echo ">> Imagens publicadas:"
gcloud artifacts docker images list "${REGISTRY}" --include-tags \
  --format="table(package.basename(),tags,createTime.date('%Y-%m-%d %H:%M'))"
