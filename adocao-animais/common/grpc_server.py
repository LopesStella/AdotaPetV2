"""Infraestrutura comum dos servidores gRPC (microsserviços).

- Escuta na porta definida pela variável PORT (o Cloud Run injeta PORT=8080).
- Interceptor que registra cada chamada em log estruturado (método, status,
  duração, request_id vindo do Gateway).
- Injeção de falhas controlada por variáveis de ambiente, usada para
  demonstrar a tolerância a falhas ao vivo:
      FAULT_RATE=0.5     -> 50% das chamadas falham com UNAVAILABLE
      FAULT_RATE=1       -> serviço "fora do ar" (todas falham)
      FAULT_DELAY_MS=3000 -> adiciona latência artificial
- Desligamento gracioso ao receber SIGTERM (enviado pelo Cloud Run).
"""

import logging
import os
import random
import signal
import time
from concurrent import futures

import grpc

from common.logging_config import request_id_var

logger = logging.getLogger("grpc_server")


def _float_env(name: str, default: float = 0.0) -> float:
    try:
        return float(os.getenv(name, default))
    except ValueError:
        return default


class ObservabilityInterceptor(grpc.ServerInterceptor):
    def __init__(self, service_name: str):
        self.service_name = service_name
        self.fault_rate = min(max(_float_env("FAULT_RATE"), 0.0), 1.0)
        self.fault_delay = _float_env("FAULT_DELAY_MS") / 1000

        if self.fault_rate or self.fault_delay:
            logger.warning(
                "INJEÇÃO DE FALHAS ATIVA: FAULT_RATE=%s FAULT_DELAY_MS=%s",
                self.fault_rate,
                int(self.fault_delay * 1000),
                extra={
                    "event": "fault_injection_enabled",
                    "fault_rate": self.fault_rate,
                    "fault_delay_ms": int(self.fault_delay * 1000),
                },
            )

    def intercept_service(self, continuation, handler_call_details):
        handler = continuation(handler_call_details)

        if handler is None or handler.unary_unary is None:
            return handler

        inner = handler.unary_unary
        method = handler_call_details.method.rsplit("/", 1)[-1]
        metadata = dict(handler_call_details.invocation_metadata or ())
        interceptor = self
        is_probe = metadata.get("x-health-probe") == "1"

        def wrapper(request, context):
            token = request_id_var.set(metadata.get("x-request-id", ""))
            start = time.perf_counter()
            status = "OK"

            try:
                if interceptor.fault_delay:
                    time.sleep(interceptor.fault_delay)

                if interceptor.fault_rate and random.random() < interceptor.fault_rate:
                    status = "UNAVAILABLE"
                    logger.warning(
                        "Falha simulada em %s", method,
                        extra={"event": "fault_injected", "grpc_method": method},
                    )
                    context.abort(
                        grpc.StatusCode.UNAVAILABLE,
                        f"Falha simulada no serviço {interceptor.service_name}.",
                    )

                return inner(request, context)

            except Exception:
                code = getattr(context, "code", lambda: None)()
                if code is not None:
                    status = code.name
                elif status == "OK":
                    status = "INTERNAL"
                    logger.exception("Erro não tratado em %s", method)
                raise

            finally:
                duration_ms = round((time.perf_counter() - start) * 1000, 1)
                level = logging.INFO if status in ("OK", "NOT_FOUND") else logging.WARNING
                if is_probe and status in ("OK", "NOT_FOUND"):
                    level = logging.DEBUG  # sondas de saúde não poluem o log
                logger.log(
                    level,
                    "%s %s %sms",
                    method,
                    status,
                    duration_ms,
                    extra={
                        "event": "grpc_request",
                        "grpc_method": method,
                        "grpc_status": status,
                        "duration_ms": duration_ms,
                    },
                )
                request_id_var.reset(token)

        return grpc.unary_unary_rpc_method_handler(
            wrapper,
            request_deserializer=handler.request_deserializer,
            response_serializer=handler.response_serializer,
        )


def run_server(service_name: str, register, default_port: int) -> None:
    """Cria, inicia e mantém o servidor gRPC até receber SIGTERM."""
    port = int(os.getenv("PORT", default_port))
    workers = int(os.getenv("GRPC_MAX_WORKERS", "20"))

    server = grpc.server(
        futures.ThreadPoolExecutor(max_workers=workers),
        interceptors=[ObservabilityInterceptor(service_name)],
    )
    register(server)
    server.add_insecure_port(f"[::]:{port}")
    server.start()

    logger.info(
        "Microsserviço %s iniciado na porta %s", service_name, port,
        extra={"event": "server_started", "port": port},
    )

    def _shutdown(signum, _frame):
        logger.info("Sinal %s recebido, encerrando com graça...", signum)
        server.stop(grace=8)

    signal.signal(signal.SIGTERM, _shutdown)
    signal.signal(signal.SIGINT, _shutdown)

    server.wait_for_termination()
