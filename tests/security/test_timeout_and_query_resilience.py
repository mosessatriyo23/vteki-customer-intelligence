"""Regression tests for query bounds, lightweight projections, and 503/timeout resilience."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.exc import OperationalError
from sqlalchemy.exc import TimeoutError as SQLAlchemyTimeoutError
from sqlalchemy.orm import sessionmaker

from api.database import SQLITE_SCHEMA_TRANSLATE_MAP, Base, get_db
from api.main import app
from api.models import (
    Customer,
    ForecastRun,
    ModelPredictionRecord,
    ModelPredictionRun,
    NBADecision,
    Role,
    User,
)
from api.security import create_access_token, hash_password


@pytest.fixture()
def seeded_env(tmp_path):
    db_file = tmp_path / "resilience.db"
    engine = create_engine(
        f"sqlite:///{db_file}",
        connect_args={"check_same_thread": False, "timeout": 15},
        execution_options={"schema_translate_map": SQLITE_SCHEMA_TRANSLATE_MAP},
    )
    Base.metadata.create_all(bind=engine)
    session_factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)

    def override_db():
        with session_factory() as session:
            yield session

    original_override = app.dependency_overrides.get(get_db)
    original_audit_factory = getattr(app.state, "audit_session_factory", None)
    app.dependency_overrides[get_db] = override_db
    app.state.audit_session_factory = session_factory

    db = session_factory()
    role = Role(name="admin")
    db.add(role)
    db.flush()
    user = User(
        email="resilience-admin@vteki.local",
        password_hash=hash_password("ResiliencePass123!"),
        is_active=True,
        roles=[role],
    )
    db.add(user)
    db.flush()

    customers = [
        Customer(
            customer_code=f"RES-{i:04d}",
            full_name=f"Resilience Customer {i}",
            email=f"res{i}@example.com",
            segment="Active",
            is_demo=False,
        )
        for i in range(25)
    ]
    db.add_all(customers)
    db.flush()

    decisions = [
        NBADecision(
            customer_id=customers[i % len(customers)].id,
            recommended_action="RETENTION_CALL" if i % 2 == 0 else "NO_ACTION",
            rationale={
                "serving_ready": True,
                "expected_value": 125000.0,
                "no_action_reason": None if i % 2 == 0 else "FATIGUE",
            },
            status="proposed",
        )
        for i in range(60)
    ]
    db.add_all(decisions)

    run = ModelPredictionRun(
        model_version="v1-resilience",
        feature_set_version="f1",
        label_version="l1",
        prediction_type="CHURN",
        producer_version="p1",
        manifest_hash="c" * 64,
        record_count=20,
        review_status="reviewed",
        submitted_by=user.id,
        reviewed_by=user.id,
        usage_approved=True,
        usage_decided_by=user.id,
        manifest={"is_simulated": False},
    )
    db.add(run)
    db.flush()
    records = [
        ModelPredictionRecord(
            run_id=run.id,
            customer_id=f"GC-RES-{i}",
            cutoff_at="2026-01-01T00:00:00+00:00",
            score=0.81,
            band="HIGH",
            contract_status="CONTRACT_COMPLIANT",
            record_fingerprint=f"{i:064x}",
            reason_codes=[{"code": "R1"}],
            source_record={"clv_amount": 500000.0},
        )
        for i in range(20)
    ]
    db.add_all(records)

    fruns = [
        ForecastRun(
            forecast_id=f"{i:064x}",
            source_batch_id="d" * 64,
            horizon_months=3,
            method_version="v1",
            result={
                "monthly_history": [{"month": "2026-01", "revenue": 1000}],
                "scenario": {"label": "ASSUMPTION_ONLY"} if i % 2 == 0 else None,
            },
            created_by=user.id,
        )
        for i in range(6)
    ]
    db.add_all(fruns)
    db.commit()
    headers = {"Authorization": f"Bearer {create_access_token(user)}"}
    db.close()

    try:
        yield TestClient(app), engine, headers
    finally:
        if original_override is not None:
            app.dependency_overrides[get_db] = original_override
        else:
            app.dependency_overrides.pop(get_db, None)
        if original_audit_factory is not None:
            app.state.audit_session_factory = original_audit_factory
        elif hasattr(app.state, "audit_session_factory"):
            delattr(app.state, "audit_session_factory")
        engine.dispose()


def test_summary_monitoring_and_forecast_runs_have_bounded_queries(seeded_env):
    client, engine, headers = seeded_env
    expected_max_queries = {
        "/decisions/summary": 8,
        "/monitoring/metrics": 5,
        "/forecasts": 5,
        "/forecasts/revenue/runs": 5,
    }
    for path, max_queries in expected_max_queries.items():
        queries: list[str] = []

        def on_query(_conn, _cursor, statement, *_args):
            queries.append(statement)

        event.listen(engine, "before_cursor_execute", on_query)
        try:
            resp = client.get(path, headers=headers)
        finally:
            event.remove(engine, "before_cursor_execute", on_query)

        assert resp.status_code == 200, f"{path} failed: {resp.status_code} {resp.text}"
        assert (
            len(queries) <= max_queries
        ), f"{path} ran {len(queries)} SQL queries (expected <= {max_queries})"

    runs_resp = client.get("/forecasts/revenue/runs", headers=headers)
    assert runs_resp.status_code == 200
    runs_body = runs_resp.json()
    assert runs_body["empty"] is False
    assert len(runs_body["runs"]) == 6
    has_scenario_flags = [item["has_scenario"] for item in runs_body["runs"]]
    assert True in has_scenario_flags and False in has_scenario_flags


def test_concurrent_summary_and_forecast_requests_succeed(seeded_env):
    client, _engine, headers = seeded_env
    paths = [
        "/decisions/summary",
        "/monitoring/metrics",
        "/forecasts",
        "/forecasts/revenue/runs",
    ]

    def fetch(path: str) -> tuple[str, int]:
        response = client.get(path, headers=headers)
        return path, response.status_code

    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(fetch, paths * 2))

    for path, status in results:
        assert status == 200, f"Concurrent request to {path} returned {status}"


def test_pool_timeout_and_db_disconnect_return_503_with_retry_after(seeded_env):
    client, _engine, headers = seeded_env

    for exc in (
        SQLAlchemyTimeoutError("QueuePool limit of size 1 overflow 0 reached"),
        OperationalError("SELECT 1", {}, Exception("connection closed")),
    ):
        original = app.dependency_overrides.get(get_db)

        def failing_db(_exc=exc):
            raise _exc
            yield  # pragma: no cover

        app.dependency_overrides[get_db] = failing_db
        try:
            resp = client.get("/decisions/summary", headers=headers)
        finally:
            if original is not None:
                app.dependency_overrides[get_db] = original
            else:
                app.dependency_overrides.pop(get_db, None)

        assert resp.status_code == 503
        assert resp.headers.get("Retry-After") == "2"
        assert resp.headers.get("X-Request-ID")
        assert resp.headers.get("X-Correlation-ID")
