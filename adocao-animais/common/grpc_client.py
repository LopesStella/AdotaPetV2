"""Criação de canais gRPC.

Formatos aceitos para o endereço (variáveis *_SERVICE_ADDR):

    localhost:50051                                   -> canal sem TLS (dev / docker compose)
    animais-xxxx-rj.a.run.app:443                     -> canal TLS (Cloud Run)
    https://animais-xxxx-rj.a.run.app                 -> canal TLS (Cloud Run)

No Cloud Run o serviço gRPC é publicado com HTTP/2 de ponta a ponta
(``--use-http2``) e o TLS é terminado pelo próprio Google.

Se GRPC_AUTH=id_token, cada chamada leva um ID token do Google obtido no
metadata server do Cloud Run. Assim os microsserviços podem ser privados
(``--no-allow-unauthenticated``) e aceitar apenas a conta de serviço da
aplicação (papel roles/run.invoker).
"""

import logging
import os
import threading
import time
import urllib.request

import grpc

logger = logging.getLogger("grpc_client")

_METADATA_URL = (
    "http://metadata.google.internal/computeMetadata/v1/instance/"
    "service-accounts/default/identity?audience={audience}"
)

# O retry de aplicação, com logs e circuit breaker, fica em
# common/resilience.py. Aqui ficam só opções de conexão/reconexão.
_CHANNEL_OPTIONS = [
    ("grpc.keepalive_time_ms", 30000),
    ("grpc.keepalive_timeout_ms", 10000),
    ("grpc.keepalive_permit_without_calls", 0),
    ("grpc.initial_reconnect_backoff_ms", 500),
    ("grpc.max_reconnect_backoff_ms", 5000),
]


def parse_address(address: str) -> tuple[str, bool]:
    """Retorna (host:porta, usa_tls)."""
    address = address.strip().rstrip("/")

    if address.startswith("https://"):
        host = address[len("https://"):]
        return (host if ":" in host else f"{host}:443"), True

    if address.startswith("http://"):
        host = address[len("http://"):]
        return (host if ":" in host else f"{host}:80"), False

    force_tls = os.getenv("GRPC_TLS", "auto").lower()
    use_tls = address.endswith(":443") if force_tls == "auto" else force_tls == "true"
    return address, use_tls


class _IdTokenAuth(grpc.AuthMetadataPlugin):
    """Anexa 'authorization: Bearer <ID token>' em cada chamada."""

    def __init__(self, audience: str):
        self.audience = audience
        self._token = ""
        self._expires_at = 0.0
        self._lock = threading.Lock()

    def _fetch(self) -> str:
        req = urllib.request.Request(
            _METADATA_URL.format(audience=self.audience),
            headers={"Metadata-Flavor": "Google"},
        )
        with urllib.request.urlopen(req, timeout=3) as resp:
            return resp.read().decode()

    def __call__(self, context, callback):
        try:
            with self._lock:
                if time.time() > self._expires_at:
                    self._token = self._fetch()
                    # ID tokens valem 1h; renovamos com folga.
                    self._expires_at = time.time() + 45 * 60
                token = self._token
            callback((("authorization", f"Bearer {token}"),), None)
        except Exception as exc:  # noqa: BLE001
            logger.error("Falha ao obter ID token: %s", exc)
            callback((), exc)


def create_channel(address: str) -> grpc.Channel:
    target, use_tls = parse_address(address)

    if not use_tls:
        logger.info("Canal gRPC sem TLS para %s", target)
        return grpc.insecure_channel(target, options=_CHANNEL_OPTIONS)

    credentials = grpc.ssl_channel_credentials()

    if os.getenv("GRPC_AUTH", "none").lower() == "id_token":
        audience = "https://" + target.rsplit(":", 1)[0]
        call_creds = grpc.metadata_call_credentials(_IdTokenAuth(audience))
        credentials = grpc.composite_channel_credentials(credentials, call_creds)
        logger.info("Canal gRPC TLS + ID token para %s", target)
    else:
        logger.info("Canal gRPC TLS para %s", target)

    return grpc.secure_channel(target, credentials, options=_CHANNEL_OPTIONS)
