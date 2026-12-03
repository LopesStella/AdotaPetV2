#!/usr/bin/env bash
# Assistente de configuração: faz algumas perguntas e preenche sozinho
#   deploy/config.sh (ID do projeto), env/banco.yaml e env/gateway.yaml.
# Gera automaticamente o JWT_SECRET e o hash da senha do usuário "admin",
# e testa a conexão com o banco antes de terminar.
#
#   bash deploy/configurar.sh
set -euo pipefail
cd "$(dirname "$0")/.."

echo "=============================================================="
echo " AdotaPet - assistente de configuração"
echo " (Enter aceita o valor entre colchetes)"
echo "=============================================================="

ask() {  # ask "pergunta" "padrão" -> resposta
  local answer
  read -r -p "$1 [${2}]: " answer
  echo "${answer:-$2}"
}
ask_secret() {  # não mostra o que é digitado
  local answer
  read -r -s -p "$1: " answer; echo >&2
  echo "$answer"
}

# ---------------------------------------------------------------- projeto
DEFAULT_PROJECT="$(gcloud config get-value project 2>/dev/null || true)"
PROJECT_ID="$(ask "1) ID do projeto no Google Cloud" "${DEFAULT_PROJECT:-}")"
[[ -n "$PROJECT_ID" ]] || { echo "ERRO: informe o ID do projeto."; exit 1; }

# ---------------------------------------------------------------- banco
echo
echo "No Supabase: botão 'Connect' (topo) > aba 'Session pooler'."
DB_HOST="$(ask "2) Host do Session pooler" "aws-0-sa-east-1.pooler.supabase.com")"
DB_PORT="$(ask "3) Porta" "5432")"
DB_USER="$(ask "4) Usuário (começa com postgres.)" "postgres.")"
DB_PASSWORD="$(ask_secret "5) Senha do banco do Supabase")"
[[ -n "$DB_PASSWORD" ]] || { echo "ERRO: a senha do banco é obrigatória."; exit 1; }

# ---------------------------------------------------------------- login do site
echo
DEMO_PASSWORD="$(ask_secret "6) Crie a senha do usuário 'admin' do site (Enter = adotapet2026)")"
DEMO_PASSWORD="${DEMO_PASSWORD:-adotapet2026}"

echo
echo ">> Preparando ferramentas (só na primeira vez demora um pouco)..."
# Ambiente Python próprio, fora do projeto (não vai para o Git).
TOOLS="${HOME}/.adotapet-tools"
PKGS=("pwdlib[argon2]" "pg8000>=1.31,<2")
if [[ -x "$TOOLS/bin/python" ]] || python3 -m venv "$TOOLS" >/dev/null 2>&1; then
  PY="$TOOLS/bin/python"
  "$PY" -m pip install --quiet --disable-pip-version-check "${PKGS[@]}"
else
  PY=python3
  python3 -m pip install --user --quiet --disable-pip-version-check "${PKGS[@]}" 2>/dev/null || \
    python3 -m pip install --user --quiet --break-system-packages "${PKGS[@]}"
fi

echo ">> Testando a conexão com o banco..."
if ! DB_HOST="$DB_HOST" DB_PORT="$DB_PORT" DB_USER="$DB_USER" DB_PASSWORD="$DB_PASSWORD" \
  "$PY" - <<'PY'
import os, sys, pg8000.native
try:
    c = pg8000.native.Connection(
        user=os.environ["DB_USER"], password=os.environ["DB_PASSWORD"],
        host=os.environ["DB_HOST"], port=int(os.environ["DB_PORT"]),
        database="postgres", ssl_context=True, timeout=15)
    c.run("SELECT 1"); c.close()
except Exception as e:
    print(f"   Falhou: {e}")
    sys.exit(1)
PY
then
  echo
  echo "ERRO: não consegui conectar no Supabase. Confira:"
  echo "  - o projeto do Supabase não está pausado (se estiver, clique em 'Restore')"
  echo "  - host/usuário/porta copiados da aba 'Session pooler'"
  echo "  - a senha (se esqueceu: Project Settings > Database > Reset password)"
  echo "Depois rode de novo: bash deploy/configurar.sh"
  exit 1
fi
echo "   Conexão OK."

# ---------------------------------------------------------------- grava arquivos
export PROJECT_ID DB_HOST DB_PORT DB_USER DB_PASSWORD DEMO_PASSWORD
export JWT_SECRET="$("$PY" -c 'import secrets; print(secrets.token_hex(32))')"

"$PY" - <<'PY'
import json, os, re
from pathlib import Path
from pwdlib import PasswordHash

e = os.environ
q = json.dumps  # string JSON = string YAML válida (aspas e $ ficam seguros)

Path("env/banco.yaml").write_text(
    "# Gerado por deploy/configurar.sh (NÃO versionar)\n"
    f"DB_HOST: {q(e['DB_HOST'])}\n"
    f"DB_PORT: {q(e['DB_PORT'])}\n"
    'DB_NAME: "postgres"\n'
    f"DB_USER: {q(e['DB_USER'])}\n"
    f"DB_PASSWORD: {q(e['DB_PASSWORD'])}\n"
    'DB_SSL: "true"\n'
    'DB_POOL_SIZE: "2"\n'
    'DB_MAX_OVERFLOW: "1"\n', encoding="utf-8")

senha_hash = PasswordHash.recommended().hash(e["DEMO_PASSWORD"])
Path("env/gateway.yaml").write_text(
    "# Gerado por deploy/configurar.sh (NÃO versionar)\n"
    f"JWT_SECRET: {q(e['JWT_SECRET'])}\n"
    'JWT_EXPIRE_MINUTES: "120"\n'
    'DEMO_USERNAME: "admin"\n'
    f"DEMO_PASSWORD_HASH: {q(senha_hash)}\n"
    'RETRY_MAX_ATTEMPTS: "4"\n'
    'RETRY_BASE_DELAY: "0.2"\n'
    'GRPC_TIMEOUT: "5"\n'
    'CB_FAILURE_THRESHOLD: "3"\n'
    'CB_RESET_TIMEOUT: "20"\n', encoding="utf-8")

cfg = Path("deploy/config.sh")
texto = re.sub(r'PROJECT_ID="\$\{PROJECT_ID:-[^}]*\}"',
               f'PROJECT_ID="${{PROJECT_ID:-{e["PROJECT_ID"]}}}"', cfg.read_text())
cfg.write_text(texto)
PY

gcloud config set project "$PROJECT_ID" >/dev/null 2>&1 || true

echo
echo "=============================================================="
echo " Configuração salva!"
echo "   Projeto GCP ........ $PROJECT_ID"
echo "   Login do site ...... usuário: admin   senha: a que você escolheu"
echo " Próximo passo: bash deploy/fazer-tudo.sh"
echo "=============================================================="
