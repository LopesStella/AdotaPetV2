"""Aplica as migrações SQL de db/migrations no banco configurado.

Uso local (com .env):
    python -m scripts.migrate            # aplica pendentes
    python -m scripts.migrate --status   # só lista

No GCP roda como Cloud Run Job (ver deploy/02-deploy.sh), usando a imagem
do microsserviço de Animais e as mesmas variáveis de ambiente do banco.

Cada arquivo é aplicado uma única vez, em ordem, dentro de uma transação, e
registrado na tabela schema_migrations.
"""

import argparse
import sys
from pathlib import Path

from dotenv import load_dotenv
from sqlalchemy import text

load_dotenv()

from common.db import build_engine, wait_for_database  # noqa: E402

MIGRATIONS_DIR = Path(__file__).resolve().parent.parent / "db" / "migrations"


def split_statements(sql: str) -> list[str]:
    """Divide o SQL em comandos, respeitando aspas, $$ ... $$ e comentários."""
    statements, buf = [], []
    i, n = 0, len(sql)
    in_single = in_dollar = in_line_comment = False

    while i < n:
        ch = sql[i]
        nxt = sql[i + 1] if i + 1 < n else ""

        if in_line_comment:
            if ch == "\n":
                in_line_comment = False
                buf.append(ch)
            i += 1
            continue

        if not in_single and not in_dollar and ch == "-" and nxt == "-":
            in_line_comment = True
            i += 2
            continue

        if not in_dollar and ch == "'":
            in_single = not in_single
        elif not in_single and ch == "$" and nxt == "$":
            in_dollar = not in_dollar
            buf.append("$$")
            i += 2
            continue
        elif ch == ";" and not in_single and not in_dollar:
            stmt = "".join(buf).strip()
            if stmt:
                statements.append(stmt)
            buf = []
            i += 1
            continue

        buf.append(ch)
        i += 1

    tail = "".join(buf).strip()
    if tail:
        statements.append(tail)
    return statements


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--status", action="store_true", help="apenas listar")
    args = parser.parse_args()

    engine = build_engine()
    wait_for_database(engine)

    with engine.begin() as conn:
        conn.execute(
            text(
                "CREATE TABLE IF NOT EXISTS schema_migrations ("
                " version VARCHAR(200) PRIMARY KEY,"
                " applied_at TIMESTAMPTZ NOT NULL DEFAULT now())"
            )
        )
        applied = {
            row[0] for row in conn.execute(text("SELECT version FROM schema_migrations"))
        }

    files = sorted(MIGRATIONS_DIR.glob("*.sql"))
    pending = [f for f in files if f.name not in applied]

    for f in files:
        mark = "aplicada" if f.name in applied else "PENDENTE"
        print(f"[{mark}] {f.name}")

    if args.status:
        return 0

    if not pending:
        print("Nenhuma migração pendente.")
        return 0

    for f in pending:
        print(f"Aplicando {f.name} ...")
        try:
            with engine.begin() as conn:
                for stmt in split_statements(f.read_text(encoding="utf-8")):
                    conn.exec_driver_sql(stmt)
                conn.execute(
                    text("INSERT INTO schema_migrations (version) VALUES (:v)"),
                    {"v": f.name},
                )
        except Exception as exc:  # noqa: BLE001
            print(f"ERRO em {f.name}: {exc}", file=sys.stderr)
            return 1
        print(f"OK {f.name}")

    print("Migrações concluídas.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
