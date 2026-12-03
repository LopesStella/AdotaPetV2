"""Gera o Relatório Técnico (PDF, até 5 páginas) do AdotaPet.

    pip install reportlab matplotlib
    python docs/relatorio/gerar_relatorio.py

Se existir adocao-animais/deploy/urls.txt (criado pelo deploy/02-deploy.sh),
a tabela de URLs é preenchida automaticamente com os links reais.
Edite INTEGRANTES abaixo antes de gerar a versão final.
"""

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch  # noqa: E402
from reportlab.lib import colors  # noqa: E402
from reportlab.lib.enums import TA_CENTER, TA_JUSTIFY  # noqa: E402
from reportlab.lib.pagesizes import A4  # noqa: E402
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet  # noqa: E402
from reportlab.lib.units import cm  # noqa: E402
from reportlab.pdfbase import pdfmetrics  # noqa: E402
from reportlab.pdfbase.ttfonts import TTFont  # noqa: E402
from reportlab.platypus import (  # noqa: E402
    Image,
    KeepTogether,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

ROOT = Path(__file__).resolve().parents[2]
OUT_DIR = ROOT / "docs"
URLS_FILE = ROOT / "adocao-animais" / "deploy" / "urls.txt"
DIAGRAM = Path(__file__).resolve().parent / "arquitetura.png"

INTEGRANTES = "Humberto Henry Gontijo Braga · Rodrigo Yuji Okida Tamoto · Stella Lopes Moreira"
DISCIPLINA = "Trabalho Final: Sistema Completo em Nuvem"
import os  # noqa: E402
REPO_URL = os.getenv("REPO_URL", "https://github.com/LopesStella/AdotaPetV2")

# ------------------------------------------------------------------ fontes
FONT, FONT_B = "Helvetica", "Helvetica-Bold"
for regular, bold in (
    ("/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
     "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf"),
    ("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
     "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
    ("C:/Windows/Fonts/arial.ttf", "C:/Windows/Fonts/arialbd.ttf"),
):
    if Path(regular).exists() and Path(bold).exists():
        pdfmetrics.registerFont(TTFont("Body", regular))
        pdfmetrics.registerFont(TTFont("Body-Bold", bold))
        pdfmetrics.registerFontFamily("Body", normal="Body", bold="Body-Bold")
        FONT, FONT_B = "Body", "Body-Bold"
        break

GREEN = colors.HexColor("#2f6b45")
LIGHT = colors.HexColor("#eef4ef")


# ------------------------------------------------------------------ diagrama
def desenhar_diagrama(path: Path) -> None:
    fig, ax = plt.subplots(figsize=(10, 5.6), dpi=200)
    ax.set_xlim(0, 100)
    ax.set_ylim(0, 56)
    ax.axis("off")

    def box(x, y, w, h, title, sub="", fc="#ffffff", ec="#2f6b45", bold=True):
        ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.4,rounding_size=1.2",
                                    fc=fc, ec=ec, lw=1.4))
        ax.text(x + w / 2, y + h / 2 + (1.3 if sub else 0), title, ha="center", va="center",
                fontsize=9.5, weight="bold" if bold else "normal", color="#1d2b22")
        if sub:
            ax.text(x + w / 2, y + h / 2 - 1.8, sub, ha="center", va="center",
                    fontsize=7.2, color="#45584b")

    def arrow(p1, p2, label="", color="#2f6b45", style="-|>", ls="-", lx=0, ly=0, conn="arc3"):
        ax.add_patch(FancyArrowPatch(p1, p2, arrowstyle=style, mutation_scale=12,
                                     lw=1.3, color=color, linestyle=ls, connectionstyle=conn))
        if label:
            mx, my = (p1[0] + p2[0]) / 2 + lx, (p1[1] + p2[1]) / 2 + ly
            ax.text(mx, my, label, fontsize=6.8, ha="center", va="center", color="#333",
                    bbox=dict(fc="white", ec="none", pad=0.6))

    # Região GCP
    ax.add_patch(FancyBboxPatch((14, 1.5), 64, 52, boxstyle="round,pad=0.3,rounding_size=2",
                                fc="#f3f8fd", ec="#4285f4", lw=1.6, ls="--"))
    ax.text(16, 51.2, "Google Cloud Platform · southamerica-east1 (São Paulo)",
            fontsize=8.5, color="#1a56c4", weight="bold")
    ax.add_patch(FancyBboxPatch((16.5, 13), 59, 35.5, boxstyle="round,pad=0.3,rounding_size=1.5",
                                fc="#e8f0fe", ec="#8ab4f8", lw=1))
    ax.text(18, 46.4, "Cloud Run (serverless, HTTPS gerenciado, autoscaling)",
            fontsize=7.8, color="#1a56c4")

    # Usuário
    box(1, 30, 10.5, 7, "Usuário", "navegador")

    # Cloud Run
    box(19, 31, 14, 9, "Frontend", "nginx · HTML/JS")
    box(39, 31, 15, 9, "API Gateway", "FastAPI · JWT")
    ax.text(46.5, 29.3, "retry · circuit breaker · fallback", fontsize=6.4, ha="center",
            color="#7a4b00", style="italic")
    box(61, 36.5, 13, 8, "MS Animais", "gRPC · HTTP/2")
    box(61, 22, 13, 8, "MS Adoções", "gRPC · HTTP/2")
    box(39, 15.5, 15, 6.5, "Job de migração", "Cloud Run Job", fc="#fbfdff")

    # Serviços de apoio
    box(16.5, 3, 13, 7, "Artifact Registry", "4 imagens Docker", fc="#fff8e6", ec="#c58b00")
    box(32, 3, 12, 7, "Cloud Build", "build paralelo", fc="#fff8e6", ec="#c58b00")
    box(46.5, 3, 13, 7, "Cloud Logging", "logs JSON + trace", fc="#fff8e6", ec="#c58b00")
    box(62, 3, 13.5, 7, "IAM", "SA run.invoker", fc="#fff8e6", ec="#c58b00")

    # Banco
    box(83, 26, 15.5, 11, "PostgreSQL", "gerenciado (Supabase)\nTLS · pooler", fc="#eefaf1")
    ax.text(90.7, 41.5, "tabelas: animais,\nadocoes, schema_migrations",
            fontsize=6.3, ha="center", va="bottom", color="#45584b")

    # Fluxos
    arrow((11.9, 33.5), (18.6, 35.5), "HTTPS", ly=1.6)
    arrow((33.4, 35.5), (38.6, 35.5), "REST", ly=1.6)
    ax.text(36, 33.2, "HTTPS\nBearer JWT", fontsize=6.2, ha="center", va="top", color="#333")
    arrow((54.4, 37.5), (60.6, 40), "gRPC/TLS", ly=1.8)
    arrow((54.4, 33.5), (60.6, 27), "gRPC/TLS", lx=-1.5, ly=-1.2)
    arrow((67.5, 30.4), (67.5, 36.1), "gRPC", lx=3)
    arrow((74.4, 40.5), (82.6, 33.5), "SQL/TLS", ly=1.6)
    arrow((74.4, 26), (82.6, 29), "SQL/TLS", ly=-1.6)
    arrow((54.4, 18.5), (90.7, 25.3), ls="--", conn="angle,angleA=0,angleB=90,rad=0")
    ax.text(78, 17.2, "migrações SQL", fontsize=6.8, ha="center", color="#333")
    arrow((38, 6.5), (30, 6.5), color="#c58b00")
    arrow((23, 10.4), (23, 30.6), "pull das\nimagens", color="#c58b00", ls=":", lx=-3)

    fig.tight_layout(pad=0.2)
    fig.savefig(path, bbox_inches="tight")
    plt.close(fig)


# ------------------------------------------------------------------ URLs
def ler_urls() -> list[list[str]]:
    padrao = [
        ["Frontend", "adotapet-frontend", "https://adotapet-frontend-XXXX.southamerica-east1.run.app"],
        ["API Gateway", "adotapet-gateway", "https://adotapet-gateway-XXXX.southamerica-east1.run.app"],
        ["API Gateway (Swagger)", "adotapet-gateway", "https://adotapet-gateway-XXXX.southamerica-east1.run.app/docs"],
        ["Microsserviço de Animais (gRPC)", "adotapet-animais", "https://adotapet-animais-XXXX.southamerica-east1.run.app"],
        ["Microsserviço de Adoções (gRPC)", "adotapet-adocao", "https://adotapet-adocao-XXXX.southamerica-east1.run.app"],
    ]
    if not URLS_FILE.exists():
        return padrao
    urls = [line.split()[-1] for line in URLS_FILE.read_text().splitlines() if line.strip()]
    return [[a, b, u] for (a, b, _), u in zip(padrao, urls)]


# ------------------------------------------------------------------ PDF
def main() -> None:
    desenhar_diagrama(DIAGRAM)

    ss = getSampleStyleSheet()
    body = ParagraphStyle("b", parent=ss["Normal"], fontName=FONT, fontSize=9.6,
                          leading=12.6, alignment=TA_JUSTIFY, spaceAfter=4)
    h1 = ParagraphStyle("h1", parent=body, fontName=FONT_B, fontSize=12, leading=15,
                        textColor=GREEN, spaceBefore=7, spaceAfter=3, alignment=0)
    title = ParagraphStyle("t", parent=body, fontName=FONT_B, fontSize=16, leading=20,
                           alignment=TA_CENTER, textColor=GREEN, spaceAfter=2)
    sub = ParagraphStyle("s", parent=body, alignment=TA_CENTER, fontSize=9.5, textColor=colors.HexColor("#45584b"))
    cell = ParagraphStyle("c", parent=body, fontSize=8.3, leading=10.4, alignment=0, spaceAfter=0)
    cellb = ParagraphStyle("cb", parent=cell, fontName=FONT_B, textColor=colors.white)
    bullet = ParagraphStyle("bl", parent=body, leftIndent=11, bulletIndent=2, spaceAfter=2)
    caption = ParagraphStyle("cap", parent=body, fontSize=8, alignment=TA_CENTER, textColor=colors.HexColor("#555"))

    def P(t, s=body):
        return Paragraph(t, s)

    def B(t):
        return Paragraph(t, bullet, bulletText="•")

    def tabela(rows, widths, header=True):
        data = [[P(c, cellb if (header and i == 0) else cell) for c in r] for i, r in enumerate(rows)]
        t = Table(data, colWidths=widths, repeatRows=1 if header else 0)
        style = [
            ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#b9c9bd")),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("TOPPADDING", (0, 0), (-1, -1), 3),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, LIGHT]),
        ]
        if header:
            style.append(("BACKGROUND", (0, 0), (-1, 0), GREEN))
        t.setStyle(TableStyle(style))
        return t

    W = A4[0] - 3.6 * cm
    s = []

    s += [
        P("AdotaPet — Sistema Completo em Nuvem", title),
        P(f"Relatório Técnico · {DISCIPLINA}<br/>Sistemas de Informação — INF/UFG · {INTEGRANTES}", sub),
        Spacer(1, 6),
    ]

    # 1
    s += [P("1. Contextualização e motivação", h1),
          P("Abrigos e ONGs de proteção animal costumam controlar animais disponíveis e pedidos de adoção em "
            "planilhas e mensagens, o que gera dados desatualizados e, principalmente, o risco de um mesmo "
            "animal ser prometido a duas famílias. O <b>AdotaPet</b> centraliza o cadastro de animais "
            "(cães e gatos) e o fluxo de solicitações de adoção (pendente, aprovada ou rejeitada), garantindo "
            "que a aprovação reserve o animal de forma atômica."),
          P("Nas etapas anteriores, o sistema rodava em duas VMs do Compute Engine (<i>vm-adotai</i> com o "
            "Gateway e <i>vm-adocao</i> com os microsserviços), com processos iniciados manualmente, HTTP sem "
            "TLS na porta 8000 e IP fixo. Nesta etapa final a aplicação foi <b>containerizada e migrada para "
            "serviços 100% gerenciados</b>: Cloud Run (computação serverless com HTTPS automático), Artifact "
            "Registry (imagens), Cloud Build (build), Cloud Logging (observabilidade) e PostgreSQL gerenciado "
            "(Supabase). As VMs foram excluídas, eliminando administração de sistema operacional, abertura de "
            "portas e custo com máquinas ociosas, já que o Cloud Run escala por demanda.")]

    # 2
    s += [P("2. Arquitetura", h1),
          KeepTogether([Image(str(DIAGRAM), width=W, height=W * 0.56),
                        P("Figura 1 — Arquitetura do AdotaPet no GCP, destacando os serviços gerenciados.", caption)]),
          P("O <b>Frontend</b> é servido por nginx no Cloud Run e chama o <b>API Gateway</b> via HTTPS/REST, "
            "com autenticação JWT. O Gateway traduz as requisições para <b>gRPC</b> e as encaminha aos "
            "microsserviços de <b>Animais</b> e de <b>Adoções</b>, publicados no Cloud Run com HTTP/2 de ponta a "
            "ponta e TLS gerenciado. O serviço de Adoções também chama o de Animais (validação e reserva atômica "
            "do animal). Os microsserviços são <b>privados</b> (<i>--no-allow-unauthenticated</i>): somente a "
            "conta de serviço <i>adotapet-runtime</i>, com o papel <i>roles/run.invoker</i>, consegue invocá-los, "
            "enviando um ID token obtido no metadata server. Cada microsserviço é dono da sua tabela no "
            "PostgreSQL gerenciado, acessado via TLS pelo <i>session pooler</i>. As migrações SQL versionadas "
            "rodam como <b>Cloud Run Job</b> a cada deploy.")]

    # 3
    s += [P("3. Tecnologias e frameworks", h1),
          tabela([
              ["Camada", "Tecnologias", "Serviço gerenciado (GCP)"],
              ["Frontend", "HTML5, CSS3, JavaScript (Fetch API); nginx-unprivileged (Alpine)", "Cloud Run (HTTPS público)"],
              ["API Gateway", "Python 3.12, FastAPI, Uvicorn, Pydantic, PyJWT, pwdlib/Argon2, grpcio", "Cloud Run (HTTPS público, min 1 instância)"],
              ["Microsserviços", "Python 3.12, gRPC + Protocol Buffers, SQLAlchemy 2, pg8000", "Cloud Run (gRPC/HTTP2, privado + IAM)"],
              ["Banco de dados", "PostgreSQL; migrações SQL próprias (scripts/migrate.py)", "Supabase (DBaaS) + Cloud Run Job de migração"],
              ["Contêineres e CI", "Docker multi-stage, .dockerignore, cloudbuild.yaml, scripts gcloud", "Artifact Registry + Cloud Build"],
              ["Observabilidade", "Logs JSON estruturados (severity, request_id, trace)", "Cloud Logging"],
          ], [2.6 * cm, 8.6 * cm, W - 11.2 * cm]),
          Spacer(1, 4),
          P("<b>Dockerfiles.</b> Cada componente tem o seu Dockerfile. Nas imagens Python, o estágio "
            "<i>builder</i> instala as dependências num virtualenv e o estágio final (python:3.12-slim) copia "
            "apenas o venv e o código do serviço, sem compiladores nem cache do pip; os requisitos foram "
            "separados por componente (o Gateway não carrega SQLAlchemy e os microsserviços não carregam "
            "FastAPI). As imagens rodam com usuário não-root, leem a porta da variável <i>PORT</i> e tratam "
            "SIGTERM para desligamento gracioso. O frontend pré-compacta os arquivos (gzip) num estágio Alpine e "
            "usa nginx não-root; a URL do Gateway é injetada em tempo de execução (variável <i>API_URL</i>), "
            "de modo que a mesma imagem serve qualquer ambiente. Toda a configuração (banco, endereços dos "
            "serviços, JWT, parâmetros de retry e circuit breaker) é feita por variáveis de ambiente no "
            "painel do Cloud Run. Tamanho das imagens (compactadas, como ficam no Artifact Registry): "
            "frontend com cerca de 21 MB, Gateway com cerca de 59 MB e cada microsserviço com cerca de 60 MB.")]

    # 4
    s += [P("4. Estratégia de resiliência", h1),
          P("A tolerância a falhas foi implementada em camadas, em <i>common/resilience.py</i>, e é aplicada "
            "tanto no Gateway quanto na chamada Adoções → Animais:"),
          B("<b>Retry automático com backoff exponencial e jitter:</b> até 4 tentativas (atrasos crescentes de "
            "0,2 s a 2 s, com aleatoriedade). Só são repetidas falhas transitórias: <i>UNAVAILABLE</i> e "
            "<i>RESOURCE_EXHAUSTED</i> sempre; <i>DEADLINE_EXCEEDED</i> apenas em operações idempotentes. Erros de "
            "negócio (NOT_FOUND, INVALID_ARGUMENT, FAILED_PRECONDITION) nunca são repetidos."),
          B("<b>Idempotência:</b> ReserveAnimal, ReleaseAnimal e UpdateAdoptionStatus foram desenhadas para "
            "que repetir a mesma chamada não tenha efeito extra (a reserva guarda o <i>adoption_id</i>), o que "
            "torna os retries seguros e evita adoção duplicada."),
          B("<b>Circuit breaker por serviço de destino:</b> após 3 requisições consecutivas com falha (já depois "
            "dos retries) o circuito ABRE e as chamadas falham na hora com HTTP 503 e <i>Retry-After</i>, sem "
            "esperar timeouts. Após 20 s fica MEIO-ABERTO e libera uma chamada de teste; se ela passa, FECHA."),
          B("<b>Fallback e degradação graciosa:</b> se o serviço de Animais cair, <i>GET /animais</i> devolve "
            "a última lista conhecida com o header <i>X-Fallback: cache</i>, e o frontend mostra um aviso. A "
            "listagem de adoções continua funcionando; operações que dependem de Animais retornam 503 com "
            "mensagem clara e a adoção permanece pendente."),
          B("<b>Propagação correta de falhas:</b> quando Adoções falha por causa de Animais, a resposta leva o "
            "trailer <i>x-upstream-failure</i>; o Gateway então não repete a chamada nem abre o circuito de "
            "Adoções, evitando amplificação de retries. Além disso, Adoções propaga o <i>deadline</i>: suas "
            "tentativas contra Animais usam só o tempo que resta da requisição do Gateway, então ele responde "
            "503 com mensagem clara antes do Gateway desistir e nunca grava uma adoção depois que o cliente "
            "já recebeu erro."),
          B("<b>Compensação e integridade:</b> se a gravação da aprovação falhar após a reserva, a reserva é "
            "desfeita (ReleaseAnimal); um índice único parcial no banco impede duas adoções aprovadas para o "
            "mesmo animal."),
          B("<b>Plataforma:</b> health check <i>/health/dependencies</i> (painel de status no frontend), "
            "<i>pool_pre_ping</i> e retry na conexão inicial com o banco, autoscaling e substituição automática "
            "de instâncias pelo Cloud Run."),
          P("<b>Demonstração.</b> A variável <i>FAULT_RATE</i> do microsserviço de Animais (alterada pelo painel "
            "ou por <i>deploy/chaos.sh</i>) injeta falhas UNAVAILABLE: com 0,5 os retries mascaram as falhas e o "
            "usuário não percebe; com 1 o circuito abre e o fallback entra em ação; voltando a 0 o sistema se "
            "recupera sozinho. Também é possível simular uma queda real restringindo o ingress do serviço. Cada "
            "evento gera um log estruturado (<i>grpc_retry</i>, <i>grpc_recovered</i>, <i>circuit_state_change</i>, "
            "<i>fallback_cache</i>), filtrável no Cloud Logging e correlacionado pelo <i>request_id</i>."),
          ]

    # 5
    s += [KeepTogether([P("5. Links públicos HTTPS (Cloud Run)", h1),
          tabela([["Componente", "Serviço Cloud Run", "URL pública"]] + ler_urls(),
                 [4.2 * cm, 3.4 * cm, W - 7.6 * cm]),
          Spacer(1, 4),
          P("Os microsserviços gRPC têm URL HTTPS própria, mas exigem ID token (não respondem ao navegador). "
            f"Código-fonte, Dockerfiles, scripts de build/deploy e migrações: <b>{REPO_URL}</b>. "
            "Compute Engine: nenhuma instância ativa (VMs <i>vm-adotai</i> e <i>vm-adocao</i> excluídas).")])]

    doc = SimpleDocTemplate(
        str(OUT_DIR / "Relatorio-Tecnico-AdotaPet.pdf"), pagesize=A4,
        leftMargin=1.8 * cm, rightMargin=1.8 * cm, topMargin=1.6 * cm, bottomMargin=1.6 * cm,
        title="AdotaPet - Relatório Técnico", author=INTEGRANTES,
    )

    def rodape(canvas, d):
        canvas.saveState()
        canvas.setFont(FONT, 7.5)
        canvas.setFillColor(colors.HexColor("#777777"))
        canvas.drawRightString(A4[0] - 1.8 * cm, 0.9 * cm, f"AdotaPet · Relatório Técnico · página {d.page}")
        canvas.restoreState()

    doc.build(s, onFirstPage=rodape, onLaterPages=rodape)
    print("PDF gerado em", OUT_DIR / "Relatorio-Tecnico-AdotaPet.pdf")


if __name__ == "__main__":
    main()
