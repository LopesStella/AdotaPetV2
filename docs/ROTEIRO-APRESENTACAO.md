# Roteiro da apresentação (15 min — 03/12, 18:50, Lab 154 INF)

> Passar do tempo zera a nota de apresentação. Ensaiem com cronômetro.
> Todos os integrantes precisam falar (critério: "domínio técnico por todos").

## Preparação (antes da aula)

- [ ] `MIN_INSTANCES=1 ./deploy/02-deploy.sh` no dia (sem cold start). Depois da nota, voltar para 0.
- [ ] `./deploy/chaos.sh animais 0` (garantir FAULT_RATE=0).
- [ ] Cadastrar 3–4 animais reais e 1–2 adoções antes (para o fallback ter cache).
- [ ] Abas abertas no navegador, já logadas no console GCP:
  1. Frontend (URL do `deploy/urls.txt`), já logado
  2. Cloud Run → lista de serviços
  3. Compute Engine → Instâncias de VM (vazia)
  4. Artifact Registry → repositório `adotapet`
  5. Cloud Logging → Explorador de registros (consultas abaixo salvas)
  6. Supabase → Table editor (tabelas `animais` e `adocoes`)
- [ ] Terminal com `gcloud` autenticado, na pasta `adocao-animais/`.
- [ ] Plano B: se a rede do laboratório falhar, hotspot do celular.

## Cronograma

| Tempo | Quem | O quê |
|---|---|---|
| 0:00–1:30 | Integrante 1 | Problema de negócio (adoção de animais), motivação, o que mudou da V2 (VMs) para a V3 (serverless) |
| 1:30–3:30 | Integrante 2 | Slide do diagrama: Frontend → Gateway → 2 MSs gRPC → PostgreSQL gerenciado; Artifact Registry, Cloud Build, Cloud Logging |
| 3:30–5:00 | Integrante 3 | Dockerfiles multi-stage (venv no builder, imagem slim, usuário não-root, requirements por serviço); mostrar imagens no Artifact Registry |
| 5:00–8:00 | Integrante 1 | **Fluxo ponta a ponta ao vivo** (abaixo) |
| 8:00–12:30 | Integrante 2 + 3 | **Tolerância a falhas ao vivo** (abaixo) |
| 12:30–14:00 | Integrante 3 | **Ausência de VMs** + variáveis no painel do Cloud Run |
| 14:00–15:00 | Todos | Encerramento / 1 pergunta |

## Demo 1 — Fluxo ponta a ponta (3 min)

1. Abrir o frontend pela URL `https://adotapet-frontend-...run.app` (mostrar o cadeado HTTPS).
2. Mostrar o painel de status no topo: Gateway / Animais / Adoções verdes.
3. Cadastrar um animal → aparece na lista.
4. Ir em Adoções → solicitar adoção desse animal → aprovar.
5. Mostrar no Supabase (Table editor) as linhas gravadas em `animais` e `adocoes`
   — persistência real, sem mock.
6. Cloud Logging, consulta:
   ```
   resource.type="cloud_run_revision"
   jsonPayload.event=("http_request" OR "grpc_request")
   ```
   Clicar em um `request_id` e mostrar a mesma requisição passando pelo Gateway e
   pelos microsserviços.

## Demo 2 — Tolerância a falhas (4 min 30)

**Cenário A — falhas intermitentes (retry)**

```bash
./deploy/chaos.sh animais 0.5
```
- Aguardar a nova revisão (~15 s). Atualizar a lista de animais várias vezes:
  continua funcionando.
- Cloud Logging: `jsonPayload.event=("grpc_retry" OR "grpc_recovered")` →
  mostrar "Retry 1/3 … recuperado na tentativa 2".

**Cenário B — queda do microsserviço (circuit breaker + fallback)**

```bash
./deploy/chaos.sh animais 1
```
- Painel de status: Animais fica vermelho.
- Atualizar a lista de animais: aparece o banner amarelo "exibindo a última lista
  conhecida" (fallback do Gateway).
- Aba Adoções: a lista continua funcionando (falha isolada).
- Tentar cadastrar animal → mensagem 503 clara, sem travar.
- Cloud Logging: `jsonPayload.event="circuit_state_change"` → `FECHADO -> ABERTO`.

**Cenário C — recuperação automática**

```bash
./deploy/chaos.sh animais 0
```
- Após ~20 s o circuito vai para MEIO_ABERTO, a chamada de teste passa e volta
  para FECHADO. Painel fica verde e o banner some.

(Alternativa de "queda real": `./deploy/chaos.sh animais down` / `up`.)

## Demo 3 — Sem VMs e configuração no painel (1 min 30)

1. Console → Compute Engine → Instâncias de VM: **lista vazia**
   (ou `gcloud compute instances list` → "Listed 0 items").
2. Cloud Run → `adotapet-gateway` → Revisões → Variáveis e secrets:
   `ANIMAIS_SERVICE_ADDR`, `CB_FAILURE_THRESHOLD` etc.
3. Cloud Run → `adotapet-animais` → mostrar `FAULT_RATE` e o HTTP/2 ativado.

## Perguntas prováveis

- **Por que gRPC no Cloud Run?** Contratos fortes (.proto), HTTP/2; o Cloud Run
  suporta gRPC com `--use-http2` e TLS gerenciado.
- **Por que retry não duplica dados?** Só repetimos falhas onde o servidor não
  processou (`UNAVAILABLE`), e as operações sensíveis (reserva, status) são
  idempotentes.
- **Por que o circuit breaker conta requisições e não tentativas?** Para que
  falhas intermitentes sejam absorvidas pelo retry e só uma queda persistente
  abra o circuito.
- **E se houver várias instâncias do Gateway?** O estado do breaker e do cache é
  por instância; para a demo limitamos `max-instances`. Em produção, usaríamos
  um cache compartilhado (Memorystore/Redis).
- **Os microsserviços são públicos?** Não: `--no-allow-unauthenticated`; só a
  conta de serviço `adotapet-runtime` (papel `run.invoker`) consegue chamá-los,
  via ID token.
