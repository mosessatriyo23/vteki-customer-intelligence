"""Regression tests for serverless SQLAlchemy pool configuration.

Prevents QueuePool exhaustion (TimeoutError -> HTTP 500 Internal Server Error)
when Dashboard refreshWorkspace() dispatches concurrent API + audit requests.
"""

from __future__ import annotations

from api.database import _build_engine


def test_serverless_postgres_pool_handles_concurrent_dashboard_requests() -> None:
    eng = _build_engine(
        "postgresql+psycopg://user:pass@ep-example-pooler.neon.tech/vteki",
        is_serverless=True,
    )
    try:
        pool = eng.pool
        assert pool.size() >= 5
        assert pool._max_overflow >= 10
        assert pool._pre_ping is True
        assert pool._recycle == 60
        assert pool._timeout == 15
    finally:
        eng.dispose()
