# AdotaPet — Sistema Completo em Nuvem (Trabalho Final)

Sistema de adoção de animais com arquitetura de microsserviços, empacotado em
contêineres e implantado **100% em serviços gerenciados do Google Cloud**
(sem nenhuma VM do Compute Engine).

```
Navegador ──HTTPS──▶ Frontend (Cloud Run · nginx)
    │
    └────HTTPS/REST──▶ API Gateway (Cloud Run · FastAPI)
                          │  retry + circuit breaker + fallback
                          ├──gRPC/HTTP2+TLS──▶ MS Animais (Cloud Run) ──┐
                          └──gRPC/HTTP2+TLS──▶ MS Adoções (Cloud Run) ──┤──TLS──▶ PostgreSQL gerenciado (Supabase)
                                                 └──gRPC──▶ MS Animais  │
Imagens: Artifact Registry · Build: Cloud Build · Logs: Cloud Logging · Migrações: Cloud Run Job
```

O relatório técnico está em [`docs/Relatorio-Tecnico-AdotaPet.pdf`](docs/Relatorio-Tecnico-AdotaPet.pdf)
e o roteiro da apresentação em [`docs/ROTEIRO-APRESENTACAO.md`](docs/ROTEIRO-APRESENTACAO.md).
A versão anterior (VMs) continua documentada em [`README-TrabalhoV2.md`](README-TrabalhoV2.md).

## Estrutura

```
adocao-animais/
├── common/                  # código compartilhado
│   ├── resilience.py        # retry com backoff + circuit breaker
│   ├── grpc_client.py       # canal gRPC (local ou Cloud Run com TLS + ID token)
│   ├── grpc_server.py       # servidor gRPC: PORT, logs, injeção de falhas, SIGTERM
│   ├── logging_config.py    # logs JSON para o Cloud Logging
│   └── db.py                # engine SQLAlchemy (Supabase ou Cloud SQL)
├── gateway/                 # API Gateway FastAPI + Dockerfile
├── microsservicos/animais/  # MS de Animais (gRPC) + Dockerfile
├── microsservicos/adocao/   # MS de Adoções (gRPC) + Dockerfile
├── frontend/                # HTML/CSS/JS + nginx + Dockerfile
├── proto/                   # contratos .proto e código gerado
├── db/migrations/           # migrações SQL versionadas
├── scripts/migrate.py       # aplica as migrações (roda como Cloud Run Job)
├── requirements/            # dependências por componente (imagens enxutas)
├── env/*.example.yaml       # modelos das variáveis de ambiente do Cloud Run
├── deploy/                  # scripts gcloud (setup, build, deploy, VMs, caos, logs)
├── cloudbuild.yaml          # build paralelo das 4 imagens
└── docker-compose.yml       # execução local de tudo em contêineres
```

## Jeito mais fácil (Google Cloud Shell)

```bash
cd adocao-animais
bash deploy/configurar.sh     # perguntas simples; preenche config e env/*.yaml
bash deploy/fazer-tudo.sh     # 00 + 01 + 02 (publica tudo no Cloud Run)
bash deploy/03-remover-vms.sh # exclui as VMs antigas (digite "sim")
bash deploy/04-verificar.sh   # confere: 0 VMs, serviços no ar
```

## Passo a passo do deploy (manual)

Pré-requisitos: `gcloud` instalado e autenticado (`gcloud auth login`), projeto
GCP com faturamento ativo. Todos os comandos abaixo são executados dentro de
`adocao-animais/`.

### 1. Configurar

```bash
cd adocao-animais
nano deploy/config.sh                 # defina PROJECT_ID (e REGION, se quiser)

cp env/banco.example.yaml   env/banco.yaml     # credenciais do Supabase
cp env/gateway.example.yaml env/gateway.yaml   # JWT_SECRET e usuário demo
```

- **Banco (Supabase):** em *Connect → Session pooler*, copie host, porta (5432)
  e usuário (`postgres.<ref>`). O pooler é IPv4, compatível com o Cloud Run.
- **Senha do usuário demo:** `python -m scripts.gerar_hash_senha` e cole o hash
  em `DEMO_PASSWORD_HASH`.
- **JWT_SECRET:** `openssl rand -hex 32`.

Os arquivos `env/*.yaml` reais estão no `.gitignore`: nunca vão para o Git.

### 2. Preparar o projeto (uma vez)

```bash
./deploy/00-setup.sh        # APIs, Artifact Registry, conta de serviço
```

### 3. Gerar e publicar as imagens

```bash
./deploy/01-build-push.sh           # Cloud Build (sem Docker local)
# ou: ./deploy/01-build-push.sh --local
```

### 4. Implantar no Cloud Run

```bash
./deploy/02-deploy.sh
```

O script implanta, na ordem: MS Animais → job de migrações → MS Adoções →
Gateway → Frontend, e no fim imprime a tabela de URLs HTTPS (salva em
`deploy/urls.txt`). Para a apresentação, use `MIN_INSTANCES=1 ./deploy/02-deploy.sh`
para evitar *cold start*.

> Se algo falhar nas permissões entre serviços, rode
> `PRIVATE_SERVICES=false ./deploy/02-deploy.sh` (microsserviços públicos, sem ID token).

### 5. Desligar as VMs antigas

```bash
./deploy/03-remover-vms.sh   # exclui vm-adotai e vm-adocao (pede confirmação)
./deploy/04-verificar.sh     # evidências: 0 VMs, serviços Cloud Run, saúde
```

## Variáveis de ambiente

| Serviço | Variável | Descrição |
|---|---|---|
| todos | `PORT` | definida pelo Cloud Run (8080) |
| todos | `PROJECT_ID` | usado para correlacionar logs com o trace |
| animais, adocao, job | `DB_HOST`, `DB_PORT`, `DB_NAME`, `DB_USER`, `DB_PASSWORD`, `DB_SSL` | banco gerenciado |
| animais, adocao | `CLOUDSQL_INSTANCE` | (opcional) usar Cloud SQL via socket |
| animais, adocao | `FAULT_RATE`, `FAULT_DELAY_MS` | injeção de falhas para a demo |
| adocao, gateway | `ANIMAIS_SERVICE_ADDR` | URL do MS Animais |
| gateway | `ADOCAO_SERVICE_ADDR` | URL do MS Adoções |
| adocao, gateway | `GRPC_AUTH` | `id_token` (serviços privados) ou `none` |
| gateway | `JWT_SECRET`, `JWT_EXPIRE_MINUTES`, `DEMO_USERNAME`, `DEMO_PASSWORD_HASH` | autenticação |
| gateway | `CORS_ORIGINS` | URL do frontend |
| gateway, adocao | `RETRY_MAX_ATTEMPTS`, `RETRY_BASE_DELAY`, `GRPC_TIMEOUT` | retry |
| gateway, adocao | `CB_FAILURE_THRESHOLD`, `CB_RESET_TIMEOUT` | circuit breaker |
| frontend | `API_URL` | URL pública do Gateway |

Todas podem ser vistas/alteradas no console: **Cloud Run → serviço → Editar e
implantar nova revisão → Variáveis e secrets**.

## Tolerância a falhas

| Mecanismo | Onde | Comportamento |
|---|---|---|
| Retry com backoff exponencial + jitter | Gateway → MSs, Adoções → Animais | até 4 tentativas em `UNAVAILABLE`; `DEADLINE_EXCEEDED` só em operações idempotentes |
| Circuit breaker | por serviço de destino | abre após 3 requisições com falha; fail fast; meio-aberto após 20 s |
| Fallback (cache) | `GET /animais` | devolve a última lista conhecida com `X-Fallback: cache` (banner amarelo no frontend) |
| Isolamento de falhas | Adoções | com Animais fora, listar adoções continua funcionando; criar/aprovar retorna 503 claro |
| Propagação correta | Adoções → Gateway | falha de dependência marcada com `x-upstream-failure`: o Gateway não repete nem abre o circuito de Adoções |
| Propagação de deadline | Adoções → Animais | as tentativas usam só o tempo que resta da requisição do Gateway: Adoções responde 503 claro antes do Gateway desistir e nunca grava depois que o cliente já recebeu erro |
| Idempotência | Reserve/Release/UpdateStatus | retries seguros, sem efeito duplicado |
| Compensação | aprovação de adoção | se gravar a aprovação falhar, a reserva do animal é desfeita |
| Health check | `GET /health/dependencies` | estado de cada serviço e do circuit breaker (painel no topo do frontend) |
| Autoscaling/recuperação | Cloud Run | instâncias recriadas automaticamente; desligamento gracioso em SIGTERM |

### Simular falhas

```bash
./deploy/chaos.sh animais 0.5   # 50% de falhas -> retries mascaram, usuário não percebe
./deploy/chaos.sh animais 1     # queda total -> circuit breaker abre, fallback em cache
./deploy/chaos.sh animais 0     # recuperação -> circuito fecha sozinho
./deploy/chaos.sh animais down  # queda "real" (ingress interno) / up para voltar
./deploy/logs.sh retries        # ver retries no Cloud Logging
./deploy/logs.sh circuito       # ver mudanças de estado do circuit breaker
```

## Execução local

```bash
cd adocao-animais
cp .env.example .env               # preencha
docker compose up --build          # frontend http://localhost:8081, gateway http://localhost:8080/docs
docker compose run --rm migrate    # aplica as migrações
```

## Projeto acadêmico

Sistemas de Informação — Universidade Federal de Goiás (UFG).
