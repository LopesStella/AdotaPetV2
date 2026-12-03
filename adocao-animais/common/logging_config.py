"""Logs estruturados em JSON, no formato que o Cloud Logging entende.

No Cloud Run, tudo o que o contêiner escreve em stdout/stderr vai para o
Cloud Logging. Quando cada linha é um JSON com o campo "severity", o console
mostra o nível correto (INFO, WARNING, ERROR) e permite filtrar por qualquer
campo extra, por exemplo:

    jsonPayload.component="gateway"
    jsonPayload.event="grpc_retry"
    jsonPayload.request_id="..."
"""

import contextvars
import json
import logging
import os
import sys
from datetime import datetime, timezone

# Identificador da requisição atual (propagado Gateway -> microsserviços).
request_id_var: contextvars.ContextVar[str] = contextvars.ContextVar(
    "request_id", default=""
)
# Trace do Cloud Run (header X-Cloud-Trace-Context), usado para agrupar logs.
trace_var: contextvars.ContextVar[str] = contextvars.ContextVar(
    "trace", default=""
)

_RESERVED = set(vars(logging.makeLogRecord({})).keys()) | {"message", "asctime"}


class JsonFormatter(logging.Formatter):
    def __init__(self, component: str):
        super().__init__()
        self.component = component
        self.project_id = os.getenv("PROJECT_ID", "")

    def format(self, record: logging.LogRecord) -> str:
        entry = {
            "severity": record.levelname,
            "message": record.getMessage(),
            "time": datetime.fromtimestamp(
                record.created, tz=timezone.utc
            ).isoformat(),
            "component": self.component,
            "logger": record.name,
        }

        request_id = request_id_var.get()
        if request_id:
            entry["request_id"] = request_id

        trace = trace_var.get()
        if trace and self.project_id:
            entry["logging.googleapis.com/trace"] = (
                f"projects/{self.project_id}/traces/{trace}"
            )

        # Campos extras passados com logger.info("...", extra={...})
        for key, value in vars(record).items():
            if key not in _RESERVED and not key.startswith("_"):
                entry[key] = value

        if record.exc_info:
            entry["exception"] = self.formatException(record.exc_info)

        return json.dumps(entry, ensure_ascii=False, default=str)


def setup_logging(component: str) -> logging.Logger:
    """Configura o logger raiz e os loggers do uvicorn para JSON."""
    level = os.getenv("LOG_LEVEL", "INFO").upper()

    handler = logging.StreamHandler(sys.stdout)

    if os.getenv("LOG_FORMAT", "json").lower() == "json":
        handler.setFormatter(JsonFormatter(component))
    else:
        handler.setFormatter(
            logging.Formatter("%(asctime)s %(levelname)s [%(name)s] %(message)s")
        )

    root = logging.getLogger()
    root.handlers = [handler]
    root.setLevel(level)

    for name in ("uvicorn", "uvicorn.error", "uvicorn.access"):
        lg = logging.getLogger(name)
        lg.handlers = []
        lg.propagate = True

    return logging.getLogger(component)
