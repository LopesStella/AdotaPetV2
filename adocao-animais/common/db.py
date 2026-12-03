"""Engine SQLAlchemy configurado por variáveis de ambiente.

Banco padrão do projeto: PostgreSQL gerenciado no Supabase.
Também funciona com Cloud SQL for PostgreSQL (via conector do Cloud Run).

Variáveis:
    DB_HOST, DB_PORT, DB_NAME, DB_USER, DB_PASSWORD
    DB_SSL=true|false                  (padrão: true)
    CLOUDSQL_INSTANCE=proj:regiao:inst (opcional; usa socket Unix /cloudsql/...)
    DB_POOL_SIZE, DB_MAX_OVERFLOW
"""

import logging
import os
import time

from sqlalchemy import URL, create_engine, text
from sqlalchemy.engine import Engine

logger = logging.getLogger("db")


def build_engine() -> Engine:
    cloudsql_instance = os.getenv("CLOUDSQL_INSTANCE", "").strip()
    connect_args: dict = {"timeout": int(os.getenv("DB_CONNECT_TIMEOUT", "10"))}

    if cloudsql_instance:
        # Conector do Cloud SQL montado pelo Cloud Run (--add-cloudsql-instances)
        connect_args["unix_sock"] = (
            f"/cloudsql/{cloudsql_instance}/.s.PGSQL.5432"
        )
        host = None
        port = None
    else:
        host = os.environ["DB_HOST"]
        port = int(os.getenv("DB_PORT", "5432"))
        if os.getenv("DB_SSL", "true").lower() == "true":
            # Mesmo comportamento da versão em VM (pg8000 cria o contexto TLS).
            connect_args["ssl_context"] = True

    url = URL.create(
        drivername="postgresql+pg8000",
        username=os.environ["DB_USER"],
        password=os.environ["DB_PASSWORD"],
        host=host,
        port=port,
        database=os.getenv("DB_NAME", "postgres"),
    )

    return create_engine(
        url,
        pool_pre_ping=True,  # descarta conexões mortas antes de usar
        pool_recycle=1800,
        pool_size=int(os.getenv("DB_POOL_SIZE", "5")),
        max_overflow=int(os.getenv("DB_MAX_OVERFLOW", "5")),
        connect_args=connect_args,
    )


def wait_for_database(engine: Engine, attempts: int = 5) -> None:
    """Na inicialização, tenta conectar com backoff (banco pode estar acordando)."""
    for attempt in range(1, attempts + 1):
        try:
            with engine.connect() as conn:
                conn.execute(text("SELECT 1"))
            logger.info("Banco de dados acessível", extra={"event": "db_ready"})
            return
        except Exception as exc:  # noqa: BLE001
            if attempt == attempts:
                logger.error("Banco indisponível após %d tentativas", attempts)
                raise
            delay = 2 ** attempt
            logger.warning(
                "Banco indisponível (%s). Nova tentativa em %ss",
                exc.__class__.__name__,
                delay,
                extra={"event": "db_retry", "attempt": attempt},
            )
            time.sleep(delay)
