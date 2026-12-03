import os
import time
import uuid
from contextlib import asynccontextmanager
from pathlib import Path

import grpc
from dotenv import load_dotenv
from fastapi import Depends, FastAPI, HTTPException, Query, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

load_dotenv()

from common.grpc_client import create_channel  # noqa: E402
from common.logging_config import (  # noqa: E402
    request_id_var,
    setup_logging,
    trace_var,
)
from common.resilience import (  # noqa: E402
    CircuitBreaker,
    CircuitOpenError,
    call_with_resilience,
)
from gateway.auth import (  # noqa: E402
    authenticate_user,
    create_access_token,
    require_auth,
)
from gateway.schemas import (  # noqa: E402
    AdoptionCreate,
    AdoptionStatusUpdate,
    AnimalCreate,
    AnimalUpdate,
    LoginRequest,
)
from proto import adocao_pb2, adocao_pb2_grpc  # noqa: E402
from proto import animais_pb2, animais_pb2_grpc  # noqa: E402

logger = setup_logging("gateway")

BASE_DIR = Path(__file__).resolve().parent.parent
FRONTEND_DIR = BASE_DIR / "frontend"

# Endereços dos microsserviços (configurados no painel do Cloud Run).
# Local: localhost:50051 | Cloud Run: https://animais-xxxx.a.run.app
ANIMAIS_ADDR = os.getenv("ANIMAIS_SERVICE_ADDR", "localhost:50051")
ADOCAO_ADDR = os.getenv("ADOCAO_SERVICE_ADDR", "localhost:50052")

animal_channel = create_channel(ANIMAIS_ADDR)
adoption_channel = create_channel(ADOCAO_ADDR)

animal_client = animais_pb2_grpc.AnimalServiceStub(animal_channel)
adoption_client = adocao_pb2_grpc.AdocaoServiceStub(adoption_channel)

# Um circuit breaker por microsserviço de destino.
breakers = {
    "animais": CircuitBreaker("animais"),
    "adocao": CircuitBreaker("adocao"),
}

SERVICE_LABEL = {
    "animais": "Microsserviço de Animais",
    "adocao": "Microsserviço de Adoções",
}

# Cache da última listagem de animais bem-sucedida (fallback / degradação
# graciosa quando o microsserviço de Animais estiver fora do ar).
_animals_cache: dict = {"data": None, "at": 0.0}


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info(
        "Gateway iniciado",
        extra={
            "event": "gateway_started",
            "animais_addr": ANIMAIS_ADDR,
            "adocao_addr": ADOCAO_ADDR,
        },
    )
    yield
    animal_channel.close()
    adoption_channel.close()


app = FastAPI(
    title="AdotaPet - API Gateway",
    version="2.0.0",
    lifespan=lifespan,
)

# CORS: o frontend roda em outro serviço do Cloud Run (outra origem).
_origins = [o.strip() for o in os.getenv("CORS_ORIGINS", "*").split(",") if o.strip()]
app.add_middleware(
    CORSMiddleware,
    allow_origins=_origins,
    allow_credentials=False,  # usamos Bearer token, não cookies
    allow_methods=["GET", "POST", "PUT", "PATCH", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "X-Request-ID"],
    expose_headers=["X-Fallback", "X-Data-Age", "X-Request-ID", "Retry-After"],
)


@app.middleware("http")
async def request_context(request: Request, call_next):
    """Gera/propaga request_id e registra cada requisição em JSON."""
    rid = request.headers.get("x-request-id") or uuid.uuid4().hex[:16]
    rid_token = request_id_var.set(rid)

    trace_header = request.headers.get("x-cloud-trace-context", "")
    trace_token = trace_var.set(trace_header.split("/")[0] if trace_header else "")

    start = time.perf_counter()
    status = 500
    try:
        response = await call_next(request)
        status = response.status_code
        response.headers["X-Request-ID"] = rid
        return response
    finally:
        # /health* é consultado a cada 5s pelo painel: fica fora dos logs.
        if not request.url.path.startswith(
            ("/health", "/style.css", "/app.js", "/config.js")
        ):
            logger.info(
                "%s %s -> %s",
                request.method,
                request.url.path,
                status,
                extra={
                    "event": "http_request",
                    "http_method": request.method,
                    "path": request.url.path,
                    "status": status,
                    "duration_ms": round((time.perf_counter() - start) * 1000, 1),
                },
            )
        request_id_var.reset(rid_token)
        trace_var.reset(trace_token)


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request, exc):
    logger.warning(
        "HTTP 400 - Requisição inválida: %s %s",
        request.method,
        request.url.path,
        extra={"event": "validation_error", "errors": exc.errors()},
    )

    return JSONResponse(
        status_code=400,
        content={"detail": "Dados inválidos ou campos obrigatórios ausentes."},
    )


STATUS_MAP = {
    grpc.StatusCode.INVALID_ARGUMENT: 400,
    grpc.StatusCode.NOT_FOUND: 404,
    grpc.StatusCode.FAILED_PRECONDITION: 409,
    grpc.StatusCode.ALREADY_EXISTS: 409,
    grpc.StatusCode.UNAVAILABLE: 503,
    grpc.StatusCode.DEADLINE_EXCEEDED: 504,
    grpc.StatusCode.UNAUTHENTICATED: 503,
    grpc.StatusCode.PERMISSION_DENIED: 503,
    grpc.StatusCode.UNIMPLEMENTED: 503,
}


def call_grpc(service: str, operation: str, fn, *, idempotent: bool):
    """Chamada gRPC com retry + circuit breaker, convertendo erros em HTTP."""
    rid = request_id_var.get()
    try:
        return call_with_resilience(
            fn,
            service=service,
            operation=operation,
            breaker=breakers[service],
            idempotent=idempotent,
            metadata=(("x-request-id", rid),) if rid else None,
        )

    except CircuitOpenError as exc:
        raise HTTPException(
            status_code=503,
            detail=(
                f"{SERVICE_LABEL[service]} temporariamente indisponível. "
                f"Tente novamente em {exc.retry_after}s."
            ),
            headers={"Retry-After": str(exc.retry_after)},
        ) from exc

    except grpc.RpcError as exc:
        code = exc.code()
        status = STATUS_MAP.get(code, 502)

        if status in (503, 504):
            # Mensagens vindas de dependências (ex.: Adoções avisando que
            # Animais caiu) são repassadas; as demais viram texto genérico.
            details = exc.details() or ""
            detail = (
                details
                if code == grpc.StatusCode.UNAVAILABLE
                and details.startswith(("Microsserviço", "Não foi possível"))
                else f"{SERVICE_LABEL[service]} indisponível no momento."
            )
        else:
            detail = exc.details() or "Erro na comunicação gRPC."

        raise HTTPException(status_code=status, detail=detail) from exc


def animal_to_dict(animal):
    return {
        "id": animal.id,
        "name": animal.name,
        "species": animal.species,
        "breed": animal.breed,
        "age_years": animal.age_years,
        "description": animal.description,
        "available": animal.available,
    }


def adoption_to_dict(adoption):
    return {
        "id": adoption.id,
        "animal_id": adoption.animal_id,
        "adopter_name": adoption.adopter_name,
        "adopter_email": adoption.adopter_email,
        "status": adoption.status,
        "created_at": adoption.created_at,
    }


# ---------------- SAÚDE ----------------

@app.get("/health")
def health():
    """Liveness: o Gateway está de pé."""
    return {"status": "ok"}


def _probe(service: str, fn) -> dict:
    """Testa se um microsserviço responde (uma tentativa, timeout curto).

    Busca um id inexistente: NOT_FOUND significa que o serviço respondeu.
    Não passa pelo circuit breaker para não interferir no estado dele.
    """
    start = time.perf_counter()
    try:
        fn(timeout=3, metadata=(("x-health-probe", "1"),))
        up = True
        detail = "ok"
    except grpc.RpcError as exc:
        up = exc.code() == grpc.StatusCode.NOT_FOUND
        detail = "ok" if up else exc.code().name

    return {
        "status": "UP" if up else "DOWN",
        "detail": detail,
        "latency_ms": round((time.perf_counter() - start) * 1000, 1),
        "circuit_breaker": breakers[service].snapshot(),
    }


@app.get("/health/dependencies")
def health_dependencies():
    """Readiness detalhada usada pelo painel de status do frontend."""
    probe_id = "00000000-0000-0000-0000-000000000000"
    services = {
        "animais": _probe(
            "animais",
            lambda **kw: animal_client.GetAnimal(
                animais_pb2.GetAnimalRequest(id=probe_id), **kw
            ),
        ),
        "adocao": _probe(
            "adocao",
            lambda **kw: adoption_client.GetAdoption(
                adocao_pb2.GetAdoptionRequest(id=probe_id), **kw
            ),
        ),
    }
    overall = "UP" if all(s["status"] == "UP" for s in services.values()) else "DEGRADED"
    return {"gateway": "UP", "status": overall, "services": services}


# ---------------- AUTENTICAÇÃO ----------------

@app.post("/auth/token")
def login(data: LoginRequest):
    if not authenticate_user(data.username, data.password):
        logger.warning(
            "Login recusado", extra={"event": "login_failed", "username": data.username}
        )
        raise HTTPException(
            status_code=401,
            detail="Usuário ou senha inválidos.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    token = create_access_token(data.username)

    return {
        "access_token": token,
        "token_type": "bearer",
        "expires_in": int(os.getenv("JWT_EXPIRE_MINUTES", "60")) * 60,
    }


# ---------------- ANIMAIS ----------------

@app.post("/animais", status_code=201)
def create_animal(
    data: AnimalCreate,
    user: dict = Depends(require_auth),
):
    request = animais_pb2.CreateAnimalRequest(
        name=data.name,
        species=data.species,
        breed=data.breed,
        age_years=data.age_years,
        description=data.description,
    )

    # Não idempotente: só repete em UNAVAILABLE (requisição não processada).
    response = call_grpc(
        "animais",
        "CreateAnimal",
        lambda **kw: animal_client.CreateAnimal(request, **kw),
        idempotent=False,
    )

    return animal_to_dict(response.animal)


@app.get("/animais")
def list_animals(
    response: Response,
    available_only: bool = False,
    user: dict = Depends(require_auth),
):
    request = animais_pb2.ListAnimalsRequest(available_only=available_only)

    try:
        result = call_grpc(
            "animais",
            "ListAnimals",
            lambda **kw: animal_client.ListAnimals(request, **kw),
            idempotent=True,
        )
    except HTTPException as exc:
        # Fallback: devolve a última listagem conhecida, sinalizando no header.
        cached = _animals_cache["data"]
        if exc.status_code in (503, 504) and cached is not None:
            age = int(time.time() - _animals_cache["at"])
            logger.warning(
                "Fallback: servindo lista de animais em cache (%ss)",
                age,
                extra={"event": "fallback_cache", "data_age_seconds": age},
            )
            response.headers["X-Fallback"] = "cache"
            response.headers["X-Data-Age"] = str(age)
            data = cached
            if available_only:
                data = [a for a in data if a["available"]]
            return data
        raise

    animals = [animal_to_dict(a) for a in result.animals]

    if not available_only:
        _animals_cache["data"] = animals
        _animals_cache["at"] = time.time()

    return animals


@app.get("/animais/{animal_id}")
def get_animal(
    animal_id: str,
    user: dict = Depends(require_auth),
):
    request = animais_pb2.GetAnimalRequest(id=animal_id)

    response = call_grpc(
        "animais",
        "GetAnimal",
        lambda **kw: animal_client.GetAnimal(request, **kw),
        idempotent=True,
    )

    return animal_to_dict(response.animal)


@app.put("/animais/{animal_id}")
def update_animal(
    animal_id: str,
    data: AnimalUpdate,
    user: dict = Depends(require_auth),
):
    request = animais_pb2.UpdateAnimalRequest(
        id=animal_id,
        name=data.name,
        species=data.species,
        breed=data.breed,
        age_years=data.age_years,
        description=data.description,
        available=data.available,
    )

    # PUT com o estado completo é idempotente.
    response = call_grpc(
        "animais",
        "UpdateAnimal",
        lambda **kw: animal_client.UpdateAnimal(request, **kw),
        idempotent=True,
    )

    return animal_to_dict(response.animal)


# ---------------- ADOÇÕES ----------------

@app.post("/adocoes", status_code=201)
def create_adoption(
    data: AdoptionCreate,
    user: dict = Depends(require_auth),
):
    request = adocao_pb2.CreateAdoptionRequest(
        animal_id=data.animal_id,
        adopter_name=data.adopter_name,
        adopter_email=str(data.adopter_email),
    )

    response = call_grpc(
        "adocao",
        "CreateAdoption",
        lambda **kw: adoption_client.CreateAdoption(request, **kw),
        idempotent=False,
    )

    return adoption_to_dict(response.adoption)


@app.get("/adocoes")
def list_adoptions(
    status: str | None = Query(default=None),
    user: dict = Depends(require_auth),
):
    valid_statuses = {"pendente", "aprovada", "rejeitada"}

    if status is not None and status not in valid_statuses:
        raise HTTPException(
            status_code=400,
            detail="Status deve ser pendente, aprovada ou rejeitada.",
        )

    request = adocao_pb2.ListAdoptionsRequest(status_filter=status or "")

    response = call_grpc(
        "adocao",
        "ListAdoptions",
        lambda **kw: adoption_client.ListAdoptions(request, **kw),
        idempotent=True,
    )

    return [adoption_to_dict(a) for a in response.adoptions]


@app.get("/adocoes/{adoption_id}")
def get_adoption(
    adoption_id: str,
    user: dict = Depends(require_auth),
):
    request = adocao_pb2.GetAdoptionRequest(id=adoption_id)

    response = call_grpc(
        "adocao",
        "GetAdoption",
        lambda **kw: adoption_client.GetAdoption(request, **kw),
        idempotent=True,
    )

    return adoption_to_dict(response.adoption)


@app.patch("/adocoes/{adoption_id}/status")
def update_adoption_status(
    adoption_id: str,
    data: AdoptionStatusUpdate,
    user: dict = Depends(require_auth),
):
    request = adocao_pb2.UpdateAdoptionStatusRequest(
        id=adoption_id,
        status=data.status,
    )

    # A regra de negócio torna a mesma mudança de status idempotente.
    response = call_grpc(
        "adocao",
        "UpdateAdoptionStatus",
        lambda **kw: adoption_client.UpdateAdoptionStatus(request, **kw),
        idempotent=True,
    )

    return adoption_to_dict(response.adoption)


# Em desenvolvimento o Gateway também pode servir o frontend.
# No Cloud Run o frontend é um serviço separado (SERVE_FRONTEND=false).
if FRONTEND_DIR.exists() and os.getenv("SERVE_FRONTEND", "true").lower() == "true":
    app.mount(
        "/",
        StaticFiles(directory=str(FRONTEND_DIR), html=True),
        name="frontend",
    )
