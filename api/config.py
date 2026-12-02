import os
from datetime import timedelta


def _normalize_database_url(raw_url: str) -> str:
    """Ensure PostgreSQL URLs use psycopg (v3) rather than missing psycopg2."""
    if raw_url.startswith("postgres://"):
        return "postgresql+psycopg://" + raw_url[len("postgres://") :]
    if raw_url.startswith("postgresql://"):
        return "postgresql+psycopg://" + raw_url[len("postgresql://") :]
    return raw_url


_raw_database_url = os.getenv("DATABASE_URL") or os.getenv("POSTGRES_URL")
_is_vercel = os.getenv("VERCEL") == "1"
if not _raw_database_url and not _is_vercel:
    raise RuntimeError("DATABASE_URL is required. Configure it from .env.example.")

DATABASE_URL: str = (
    _normalize_database_url(_raw_database_url) if _raw_database_url else ""
)
JWT_SECRET = os.getenv("JWT_SECRET", "")
JWT_ALGORITHM = "HS256"
ACCESS_TOKEN_TTL = timedelta(minutes=int(os.getenv("ACCESS_TOKEN_TTL_MINUTES", "30")))

# Centralized prediction import size limits (shared by API, validator, and worker)
PREDICTION_IMPORT_MAX_RECORDS = int(
    os.getenv("PREDICTION_IMPORT_MAX_RECORDS", "100000")
)
PREDICTION_IMPORT_MAX_MANIFEST_BYTES = int(
    os.getenv("PREDICTION_IMPORT_MAX_MANIFEST_BYTES", str(1 * 1024 * 1024))
)
PREDICTION_IMPORT_MAX_HTTP_BYTES = int(
    os.getenv("PREDICTION_IMPORT_MAX_HTTP_BYTES", str(25 * 1024 * 1024))
)
PREDICTION_IMPORT_MAX_ARTIFACT_BYTES = int(
    os.getenv("PREDICTION_IMPORT_MAX_ARTIFACT_BYTES", str(200 * 1024 * 1024))
)

# Login rate limiting (temporary lockout; never permanent account lockout)
LOGIN_RATE_LIMIT_MAX_ATTEMPTS = int(os.getenv("LOGIN_RATE_LIMIT_MAX_ATTEMPTS", "5"))
LOGIN_RATE_LIMIT_WINDOW_SECONDS = int(
    os.getenv("LOGIN_RATE_LIMIT_WINDOW_SECONDS", "60")
)
LOGIN_RATE_LIMIT_LOCKOUT_SECONDS = int(
    os.getenv("LOGIN_RATE_LIMIT_LOCKOUT_SECONDS", "60")
)
