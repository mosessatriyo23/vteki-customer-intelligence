import os
from collections.abc import Generator

from sqlalchemy import create_engine
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from api.config import DATABASE_URL


class Base(DeclarativeBase):
    pass


SQLITE_SCHEMA_TRANSLATE_MAP = {
    "core": None,
    "gov": None,
    "stg": None,
    "feat": None,
    "ml": None,
    "dec": None,
    "act": None,
    "msr": None,
    "source": None,
    "identity": None,
    "customer360": None,
    "segmentation": None,
}


_is_serverless = os.getenv("VERCEL") == "1" or os.getenv("SERVERLESS") == "1"
engine: Engine
SessionLocal: sessionmaker[Session]
if _is_serverless and not DATABASE_URL.startswith("sqlite"):
    engine = create_engine(
        DATABASE_URL,
        pool_size=2,
        max_overflow=2,
        pool_pre_ping=True,
        pool_recycle=300,
    )
    SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
else:
    engine = create_engine(DATABASE_URL, pool_pre_ping=True)
    SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def get_db() -> Generator[Session, None, None]:
    with SessionLocal() as session:
        yield session
