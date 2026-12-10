"""Offline regressions for bounded serverless pools and request/audit lifetimes."""

import asyncio
import sys
import threading
import time
from collections import Counter
from types import SimpleNamespace
from uuid import uuid4

import anyio
import httpx
import pytest
from fastapi import Depends, FastAPI
from sqlalchemy import create_engine, event, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import QueuePool

from api import database
from api.audit import AuditMiddleware
from api.database import SQLITE_SCHEMA_TRANSLATE_MAP, Base, _build_engine
from api.models import AuditEvent, Role, User
from api.security import create_access_token, require_roles


@pytest.mark.parametrize("size,overflow", [(1, 0), (2, 1), (5, 10)])
def test_serverless_pool_honors_explicit_bounds(monkeypatch, size, overflow):
    monkeypatch.setenv("DB_POOL_SIZE", str(size))
    monkeypatch.setenv("DB_MAX_OVERFLOW", str(overflow))
    eng = _build_engine(
        "postgresql+psycopg://user:pass@localhost/unused", is_serverless=True
    )
    try:
        assert eng.pool.size() == size
        assert eng.pool._max_overflow == overflow
        assert eng.pool._pre_ping is True
        assert eng.pool._recycle == 60
        assert eng.pool._timeout == 15
    finally:
        eng.dispose()


def test_serverless_pool_defaults_to_one_connection_without_overflow(monkeypatch):
    monkeypatch.delenv("DB_POOL_SIZE", raising=False)
    monkeypatch.delenv("DB_MAX_OVERFLOW", raising=False)
    eng = _build_engine(
        "postgresql+psycopg://user:pass@localhost/unused", is_serverless=True
    )
    try:
        assert eng.pool.size() == 1
        assert eng.pool._max_overflow == 0
    finally:
        eng.dispose()


@pytest.mark.parametrize(
    "name,value",
    [("DB_POOL_SIZE", "0"), ("DB_POOL_SIZE", "-1"), ("DB_MAX_OVERFLOW", "-1")],
)
def test_serverless_pool_rejects_unbounded_settings(monkeypatch, name, value):
    monkeypatch.setenv(name, value)
    with pytest.raises(ValueError, match=name):
        _build_engine(
            "postgresql+psycopg://user:pass@localhost/unused", is_serverless=True
        )


def exercise_authenticated_burst(engine, monkeypatch):
    """Use real auth, yield dependency and audit persistence on the same bounded pool."""
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    monkeypatch.setattr(database, "SessionLocal", factory)
    monkeypatch.setenv("JWT_SECRET", "offline-pool-test-secret-long-enough-for-hmac")
    with factory() as session:
        role = session.scalar(select(Role).where(Role.name == "admin"))
        created_role = role is None
        if role is None:
            role = Role(name="admin")
        user = User(
            email=f"pool-{uuid4().hex}@example.com",
            password_hash="unused",
            roles=[role],
        )
        session.add(user)
        session.commit()
        token = create_access_token(user)
        user_id, role_id = user.id, role.id

    app = FastAPI()
    app.add_middleware(AuditMiddleware)
    app.state.audit_session_factory = factory

    @app.get("/protected")
    def protected(user: User = Depends(require_roles("admin"))):
        time.sleep(0.01)
        return {"id": user.id}

    failures = []

    @event.listens_for(engine, "handle_error")
    def capture_error(context):
        failures.append(type(context.original_exception).__name__)

    async def burst():
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            return await asyncio.gather(
                *[
                    client.get(
                        "/protected", headers={"Authorization": f"Bearer {token}"}
                    )
                    for _ in range(6)
                ]
            )

    try:
        responses = asyncio.run(burst())
        assert [response.status_code for response in responses] == [200] * 6
        with factory() as session:
            audits = session.scalars(
                select(AuditEvent).where(
                    AuditEvent.path == "/protected", AuditEvent.actor_id == user.id
                )
            ).all()
            assert Counter(a.request_id for a in audits) == Counter(
                r.headers["X-Request-ID"] for r in responses
            )
            assert all(a.status_code == 200 and a.actor_id == user.id for a in audits)
        assert failures == []
        assert engine.pool.checkedout() == 0
    finally:
        event.remove(engine, "handle_error", capture_error)
        # The subsequent CI bootstrap requires an empty users table. Remove only
        # this fixture's auth rows; preserve append-only audit evidence unchanged.
        with factory() as session:
            seeded_user = session.get(User, user_id)
            if seeded_user is not None:
                session.delete(seeded_user)
                session.flush()  # ORM also removes this user's role associations.
            if created_role:
                seeded_role = session.get(Role, role_id)
                if seeded_role is not None:
                    session.delete(seeded_role)
            session.commit()


@pytest.mark.parametrize("existing_admin", [False, True])
@pytest.mark.parametrize("assertion_fails", [False, True])
def test_authenticated_burst_cleans_up_only_its_auth_fixtures(
    tmp_path, monkeypatch, existing_admin, assertion_fails
):
    engine = create_engine(
        f"sqlite:///{tmp_path / 'isolation.sqlite'}",
        pool_size=1,
        max_overflow=0,
        pool_timeout=0.2,
        connect_args={"check_same_thread": False},
    ).execution_options(schema_translate_map=SQLITE_SCHEMA_TRANSLATE_MAP)
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine)
    try:
        if existing_admin:
            with factory() as session:
                session.add(
                    User(
                        email="existing@example.com",
                        password_hash="unused",
                        roles=[Role(name="admin")],
                    )
                )
                session.commit()
        if assertion_fails:
            # Fail after all requests completed to verify finally-based cleanup.
            def fail_counter(*args):
                raise AssertionError("injected audit assertion failure")

            monkeypatch.setattr(sys.modules[__name__], "Counter", fail_counter)
            with pytest.raises(AssertionError):
                exercise_authenticated_burst(engine, monkeypatch)
        else:
            exercise_authenticated_burst(engine, monkeypatch)
        with factory() as session:
            assert [u.email for u in session.scalars(select(User)).all()] == (
                ["existing@example.com"] if existing_admin else []
            )
            assert [r.name for r in session.scalars(select(Role)).all()] == (
                ["admin"] if existing_admin else []
            )
            # Audit is append-only: fixture cleanup must not delete its evidence.
            assert len(session.scalars(select(AuditEvent)).all()) == 6
    finally:
        engine.dispose()


def test_audit_insert_follows_fastapi_yield_dependency_cleanup(tmp_path, monkeypatch):
    engine = create_engine(
        f"sqlite:///{tmp_path / 'cleanup.sqlite'}",
        pool_size=1,
        max_overflow=0,
        pool_timeout=0.2,
    ).execution_options(schema_translate_map=SQLITE_SCHEMA_TRANSLATE_MAP)
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine)
    monkeypatch.setattr(database, "SessionLocal", factory)
    order = []
    loop_thread = threading.get_ident()

    def request_db():
        try:
            yield from database.get_db()
        finally:
            order.append("cleanup")

    app = FastAPI()
    app.add_middleware(AuditMiddleware)
    app.state.audit_session_factory = factory

    @app.get("/read")
    def read(db=Depends(request_db)):
        db.execute(select(User))
        return {"ok": True}

    @event.listens_for(engine, "before_cursor_execute")
    def observe_insert(conn, cursor, statement, parameters, context, executemany):
        if statement.startswith("INSERT"):
            assert order == ["cleanup"]
            assert threading.get_ident() != loop_thread
            order.append("audit")

    async def request():
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            assert (await client.get("/read")).status_code == 200

    try:
        asyncio.run(request())
        assert order == ["cleanup", "audit"]
        with factory() as session:
            assert len(session.scalars(select(AuditEvent)).all()) == 1
        assert engine.pool.checkedout() == 0
    finally:
        engine.dispose()


@pytest.mark.parametrize("outcome", ["cancel", "stream_error", "audit_error"])
def test_audit_runs_after_cleanup_off_loop_and_preserves_failure(tmp_path, outcome):
    engine = create_engine(
        f"sqlite:///{tmp_path / 'lifecycle.sqlite'}",
        pool_size=1,
        max_overflow=0,
        pool_timeout=0.2,
    ).execution_options(schema_translate_map=SQLITE_SCHEMA_TRANSLATE_MAP)
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine)
    order = []
    loop_thread = threading.get_ident()

    @event.listens_for(engine, "before_cursor_execute")
    def audit_thread(conn, cursor, statement, parameters, context, executemany):
        if statement.startswith("INSERT"):
            assert threading.get_ident() != loop_thread
            assert order == ["cleanup"]
            order.append("audit")
            if outcome == "audit_error":
                raise ValueError("test audit failure")

    original = RuntimeError("test stream failure")

    async def exercise():
        async def inner(scope, receive, send):
            try:
                await send(
                    {"type": "http.response.start", "status": 200, "headers": []}
                )
                if outcome == "cancel":
                    cancel_scope.cancel()
                    await anyio.sleep(0)
                raise original
            finally:
                order.append("cleanup")

        async def send(message):
            pass

        async def receive():
            return {"type": "http.request", "body": b""}

        scope = {
            "type": "http",
            "method": "GET",
            "path": "/stream",
            "headers": [],
            "query_string": b"",
            "scheme": "http",
            "server": ("test", 80),
            "app": SimpleNamespace(
                state=SimpleNamespace(audit_session_factory=factory)
            ),
        }
        with anyio.CancelScope() as cancel_scope:
            try:
                await AuditMiddleware(inner)(scope, receive, send)
            except anyio.get_cancelled_exc_class():
                assert outcome == "cancel"
                assert order == ["cleanup", "audit"]
                raise
            except RuntimeError as error:
                assert outcome != "cancel"
                assert error is original
            else:
                pytest.fail("Original request failure must propagate")
        if outcome == "cancel":
            assert cancel_scope.cancelled_caught

    try:
        anyio.run(exercise)
        with factory() as session:
            audits = session.scalars(select(AuditEvent)).all()
            assert len(audits) == (0 if outcome == "audit_error" else 1)
            if audits:
                assert audits[0].status_code == 200  # Already sent to the client.
        assert order == ["cleanup", "audit"]
        assert engine.pool.checkedout() == 0
    finally:
        engine.dispose()


def test_authenticated_burst_with_one_connection_persists_every_audit(
    tmp_path, monkeypatch
):
    engine = create_engine(
        f"sqlite:///{tmp_path / 'pool.sqlite'}",
        poolclass=QueuePool,
        pool_size=1,
        max_overflow=0,
        pool_timeout=0.2,
        connect_args={"check_same_thread": False},
    ).execution_options(schema_translate_map=SQLITE_SCHEMA_TRANSLATE_MAP)
    try:
        Base.metadata.create_all(engine)
        exercise_authenticated_burst(engine, monkeypatch)
    finally:
        engine.dispose()


def test_audit_middleware_retries_transient_pool_timeout(tmp_path):
    from sqlalchemy.exc import TimeoutError as SQLAlchemyTimeoutError

    engine = create_engine(
        f"sqlite:///{tmp_path / 'retry.sqlite'}",
        poolclass=QueuePool,
        pool_size=1,
        max_overflow=0,
        pool_timeout=0.2,
        connect_args={"check_same_thread": False},
    ).execution_options(schema_translate_map=SQLITE_SCHEMA_TRANSLATE_MAP)
    Base.metadata.create_all(engine)
    real_factory = sessionmaker(bind=engine, expire_on_commit=False)
    attempts = {"count": 0}

    def flaky_factory():
        attempts["count"] += 1
        if attempts["count"] <= 2:
            raise SQLAlchemyTimeoutError("QueuePool limit reached (simulated burst)")
        return real_factory()

    app = FastAPI()
    app.add_middleware(AuditMiddleware)
    app.state.audit_session_factory = flaky_factory

    @app.get("/ping")
    def ping():
        return {"ok": True}

    async def call_once():
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            return await client.get("/ping")

    try:
        response = asyncio.run(call_once())
        assert response.status_code == 200
        assert attempts["count"] == 3
        with real_factory() as session:
            audits = session.scalars(
                select(AuditEvent).where(AuditEvent.path == "/ping")
            ).all()
            assert len(audits) == 1
            assert audits[0].request_id == response.headers["X-Request-ID"]
    finally:
        engine.dispose()
