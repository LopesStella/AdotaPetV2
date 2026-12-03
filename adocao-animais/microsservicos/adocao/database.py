from dotenv import load_dotenv
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from common.db import build_engine

# Em desenvolvimento lê o .env; no Cloud Run as variáveis vêm do painel.
load_dotenv()

engine = build_engine()

SessionLocal = sessionmaker(
    bind=engine,
    autoflush=False,
    expire_on_commit=False,
)


class Base(DeclarativeBase):
    pass
