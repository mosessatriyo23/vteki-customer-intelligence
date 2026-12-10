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


def _build_engine(database_url: str, *, is_serverless: bool) -> Engine:
    if is_serverless and not database_url.startswith("sqlite"):
        # Bounds are per process, not a deployment-wide connection budget.
        pool_size = int(os.getenv("DB_POOL_SIZE", "1"))
        max_overflow = int(os.getenv("DB_MAX_OVERFLOW", "0"))
        if pool_size < 1:
            raise ValueError("DB_POOL_SIZE must be at least 1")
        if max_overflow < 0:
            raise ValueError("DB_MAX_OVERFLOW must be nonnegative")
        return create_engine(
            database_url,
            pool_size=pool_size,
            max_overflow=max_overflow,
            pool_timeout=15,
            pool_recycle=60,
            pool_pre_ping=True,
            connect_args={"connect_timeout": 10},
        )
    return create_engine(database_url, pool_pre_ping=True)


_is_serverless = os.getenv("VERCEL") == "1" or os.getenv("SERVERLESS") == "1"
engine: Engine = _build_engine(DATABASE_URL, is_serverless=_is_serverless)
SessionLocal: sessionmaker[Session] = sessionmaker(
    bind=engine, autoflush=False, expire_on_commit=False
)


def get_db() -> Generator[Session, None, None]:
    with SessionLocal() as session:
        try:
            yield session
        except Exception:
            session.rollback()
            raise
