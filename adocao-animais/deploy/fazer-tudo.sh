#!/usr/bin/env bash
# Publica TUDO no Google Cloud com um comando só:
#   prepara o projeto (00) -> gera as imagens (01) -> implanta no Cloud Run (02)
#
#   bash deploy/fazer-tudo.sh
#
# Pode ser rodado de novo sem problema (por exemplo, se a internet cair no meio).
set -euo pipefail
cd "$(dirname "$0")/.."

if [[ ! -f env/banco.yaml || ! -f env/gateway.yaml ]]; then
  echo ">> Ainda não configurado. Abrindo o assistente..."
  bash deploy/configurar.sh
fi

source deploy/config.sh
if [[ "$PROJECT_ID" == "SEU-PROJETO-GCP" ]]; then
  echo "ERRO: rode antes: bash deploy/configurar.sh"; exit 1
fi

echo; echo "######## PASSO 1/3 - preparando o projeto $PROJECT_ID (1-3 min)"
bash deploy/00-setup.sh

echo; echo "######## PASSO 2/3 - gerando as imagens no Cloud Build (5-10 min)"
if ! bash deploy/01-build-push.sh; then
  echo
  echo ">> O Cloud Build falhou (geralmente é permissão). Gerando as imagens"
  echo ">> com o Docker do próprio Cloud Shell..."
  bash deploy/01-build-push.sh --local
fi

echo; echo "######## PASSO 3/3 - publicando no Cloud Run (5-10 min)"
bash deploy/02-deploy.sh

echo
echo "##################################################################"
echo " PRONTO! Abra o endereço do 'Frontend' acima no navegador."
echo " Login: admin  /  a senha que você escolheu no assistente."
echo " Endereços salvos em: adocao-animais/deploy/urls.txt"
echo " Próximo passo: bash deploy/03-remover-vms.sh"
echo "##################################################################"
