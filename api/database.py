import os
from collections.abc import Generator

from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker
from sqlalchemy.pool import NullPool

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
if not DATABASE_URL:
    engine = None
    SessionLocal = None
elif _is_serverless and not DATABASE_URL.startswith("sqlite"):
    engine = create_engine(DATABASE_URL, poolclass=NullPool)
    SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
else:
    engine = create_engine(DATABASE_URL, pool_pre_ping=True)
    SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def get_db() -> Generator[Session, None, None]:
    if SessionLocal is None:
        raise RuntimeError("DATABASE_URL is not configured.")
    with SessionLocal() as session:
        yield session
