"""Mecanismos de tolerância a falhas para chamadas gRPC entre serviços.

1. Retry automático com backoff exponencial + jitter
   - Repete a chamada apenas em falhas transitórias (UNAVAILABLE,
     RESOURCE_EXHAUSTED e, para operações idempotentes, DEADLINE_EXCEEDED).
   - Erros de negócio (NOT_FOUND, INVALID_ARGUMENT, FAILED_PRECONDITION...)
     NUNCA são repetidos: repetir não mudaria o resultado.

2. Circuit breaker (disjuntor) por serviço de destino
   - FECHADO: chamadas passam normalmente.
   - ABERTO: depois de N falhas seguidas, as chamadas falham imediatamente
     (fail fast), sem esperar timeout, protegendo o Gateway e o serviço que
     está se recuperando.
   - MEIO-ABERTO: após o tempo de espera, uma chamada de teste é liberada;
     se der certo o circuito fecha, se falhar volta a abrir.

Cada tentativa, falha e mudança de estado gera um log estruturado, o que
permite demonstrar o mecanismo ao vivo no Cloud Logging.
"""

import logging
import os
import random
import threading
import time
from typing import Callable, TypeVar

import grpc

logger = logging.getLogger("resilience")

T = TypeVar("T")

# Falhas de infraestrutura: contam para o circuit breaker.
INFRA_FAILURES = {
    grpc.StatusCode.UNAVAILABLE,
    grpc.StatusCode.DEADLINE_EXCEEDED,
    grpc.StatusCode.RESOURCE_EXHAUSTED,
    grpc.StatusCode.UNKNOWN,
    grpc.StatusCode.UNIMPLEMENTED,   # ex.: proxy devolvendo 404/502
    grpc.StatusCode.UNAUTHENTICATED,  # ex.: IAM do Cloud Run recusando
    grpc.StatusCode.PERMISSION_DENIED,
}

# Falhas que podem ser repetidas com segurança.
RETRYABLE_ALWAYS = {
    grpc.StatusCode.UNAVAILABLE,
    grpc.StatusCode.RESOURCE_EXHAUSTED,
}
RETRYABLE_IF_IDEMPOTENT = {grpc.StatusCode.DEADLINE_EXCEEDED}


def _env_float(name: str, default: float) -> float:
    try:
        return float(os.getenv(name, default))
    except ValueError:
        return default


class CircuitOpenError(Exception):
    """Lançada quando o circuito está aberto e a chamada nem é tentada."""

    def __init__(self, service: str, retry_after: float):
        super().__init__(f"Circuito aberto para o serviço {service}.")
        self.service = service
        self.retry_after = max(1, int(retry_after))


class CircuitBreaker:
    CLOSED = "FECHADO"
    OPEN = "ABERTO"
    HALF_OPEN = "MEIO_ABERTO"

    def __init__(
        self,
        name: str,
        failure_threshold: int | None = None,
        reset_timeout: float | None = None,
    ):
        self.name = name
        self.failure_threshold = failure_threshold or int(
            _env_float("CB_FAILURE_THRESHOLD", 3)
        )
        self.reset_timeout = reset_timeout or _env_float("CB_RESET_TIMEOUT", 20)
        self._state = self.CLOSED
        self._failures = 0
        self._opened_at = 0.0
        self._half_open_in_flight = False
        self._lock = threading.Lock()

    @property
    def state(self) -> str:
        with self._lock:
            self._maybe_half_open()
            return self._state

    def snapshot(self) -> dict:
        with self._lock:
            self._maybe_half_open()
            data = {
                "state": self._state,
                "consecutive_failures": self._failures,
                "failure_threshold": self.failure_threshold,
            }
            if self._state == self.OPEN:
                data["retry_in_seconds"] = round(
                    self.reset_timeout - (time.monotonic() - self._opened_at), 1
                )
            return data

    def _maybe_half_open(self):
        if (
            self._state == self.OPEN
            and time.monotonic() - self._opened_at >= self.reset_timeout
        ):
            self._transition(self.HALF_OPEN)

    def _transition(self, new_state: str):
        old = self._state
        self._state = new_state
        if new_state == self.HALF_OPEN:
            self._half_open_in_flight = False
        logger.warning(
            "Circuit breaker de %s: %s -> %s",
            self.name,
            old,
            new_state,
            extra={
                "event": "circuit_state_change",
                "target_service": self.name,
                "from_state": old,
                "to_state": new_state,
            },
        )

    def before_call(self):
        with self._lock:
            self._maybe_half_open()
            if self._state == self.OPEN:
                remaining = self.reset_timeout - (
                    time.monotonic() - self._opened_at
                )
                raise CircuitOpenError(self.name, remaining)
            if self._state == self.HALF_OPEN:
                # Libera somente UMA chamada de teste por vez.
                if self._half_open_in_flight:
                    raise CircuitOpenError(self.name, 1)
                self._half_open_in_flight = True

    def record_success(self):
        with self._lock:
            self._failures = 0
            if self._state != self.CLOSED:
                self._transition(self.CLOSED)

    def record_failure(self):
        with self._lock:
            self._failures += 1
            if self._state == self.HALF_OPEN or (
                self._state == self.CLOSED
                and self._failures >= self.failure_threshold
            ):
                self._opened_at = time.monotonic()
                self._transition(self.OPEN)

    def record_neutral(self):
        """Resposta de negócio (ex.: NOT_FOUND): o serviço está vivo."""
        self.record_success()


def _is_upstream_failure(exc: grpc.RpcError) -> bool:
    try:
        return any(k == "x-upstream-failure" for k, _ in (exc.trailing_metadata() or ()))
    except Exception:  # noqa: BLE001
        return False


def call_with_resilience(
    fn: Callable[..., T],
    *,
    service: str,
    operation: str,
    breaker: CircuitBreaker,
    idempotent: bool,
    timeout: float | None = None,
    metadata: tuple | None = None,
    max_attempts: int | None = None,
    time_budget: float | None = None,
) -> T:
    """Executa ``fn(timeout=..., metadata=...)`` com retry + circuit breaker.

    ``fn`` deve ser algo como ``lambda **kw: stub.Metodo(request, **kw)``.

    ``time_budget`` (segundos) limita o tempo TOTAL das tentativas. Um
    microsserviço que chama outro passa aqui o prazo que ainda resta da
    requisição recebida (propagação de deadline): assim ele nunca continua
    tentando depois que quem o chamou já desistiu.
    """
    attempts = max_attempts or int(_env_float("RETRY_MAX_ATTEMPTS", 4))
    base_delay = _env_float("RETRY_BASE_DELAY", 0.2)
    max_delay = _env_float("RETRY_MAX_DELAY", 2.0)
    timeout = timeout or _env_float("GRPC_TIMEOUT", 5.0)
    deadline = (
        time.monotonic() + max(time_budget, 0.1) if time_budget is not None else None
    )

    # O circuit breaker conta REQUISIÇÕES que falharam (depois de esgotar os
    # retries), não tentativas individuais. Assim, falhas intermitentes são
    # absorvidas pelo retry e só uma queda persistente abre o circuito.
    breaker.before_call()  # pode lançar CircuitOpenError (fail fast)
    if breaker.state == CircuitBreaker.HALF_OPEN:
        attempts = 1  # chamada de teste: uma única tentativa

    for attempt in range(1, attempts + 1):
        attempt_timeout = timeout
        if deadline is not None:
            attempt_timeout = max(0.05, min(timeout, deadline - time.monotonic()))
        try:
            result = fn(timeout=attempt_timeout, metadata=metadata or ())
        except grpc.RpcError as exc:
            code = exc.code()

            if code not in INFRA_FAILURES or _is_upstream_failure(exc):
                # Erro de negócio, ou falha de uma dependência do serviço
                # chamado: o serviço respondeu, então está vivo. Não repete.
                breaker.record_neutral()
                raise

            retryable = code in RETRYABLE_ALWAYS or (
                idempotent and code in RETRYABLE_IF_IDEMPOTENT
            )

            # Backoff exponencial com jitter (aleatoriedade evita que vários
            # clientes repitam no mesmo instante).
            delay = random.uniform(
                base_delay, min(max_delay, base_delay * 2 ** attempt)
            )
            out_of_time = (
                deadline is not None
                and time.monotonic() + delay + 0.1 >= deadline
            )

            if not retryable or attempt == attempts or out_of_time:
                logger.error(
                    "Falha definitiva em %s.%s após %d tentativa(s): %s",
                    service,
                    operation,
                    attempt,
                    code.name,
                    extra={
                        "event": "grpc_failure",
                        "target_service": service,
                        "operation": operation,
                        "attempt": attempt,
                        "grpc_code": code.name,
                        "grpc_details": exc.details(),
                    },
                )
                breaker.record_failure()
                raise

            logger.warning(
                "Retry %d/%d em %s.%s (%s). Aguardando %.2fs",
                attempt,
                attempts - 1,
                service,
                operation,
                code.name,
                delay,
                extra={
                    "event": "grpc_retry",
                    "target_service": service,
                    "operation": operation,
                    "attempt": attempt,
                    "grpc_code": code.name,
                    "delay_seconds": round(delay, 3),
                },
            )
            time.sleep(delay)
            continue

        except Exception:
            # Erro inesperado (não gRPC): conta como falha e propaga.
            breaker.record_failure()
            raise

        breaker.record_success()
        if attempt > 1:
            logger.info(
                "%s.%s recuperado na tentativa %d",
                service,
                operation,
                attempt,
                extra={
                    "event": "grpc_recovered",
                    "target_service": service,
                    "operation": operation,
                    "attempt": attempt,
                },
            )
        return result

    raise RuntimeError("inalcançável")
