"""Forecast per segmen dan skenario (Item #8, FR-FCT-001/002): invarian dan label jujur."""

import os
from datetime import datetime, timezone

os.environ["JWT_SECRET"] = "test-only-secret-that-is-long-enough-for-hmac"
os.environ["DATABASE_URL"] = "sqlite://"

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from api.database import SQLITE_SCHEMA_TRANSLATE_MAP, Base, get_db
from api.main import app
from api.models import Role, User
from api.security import hash_password
from api.source_segments import UNMAPPED, build_scenario, segment_breakdown

ROLES = ("admin", "analyst", "campaign_manager", "operator")
BATCH = "c" * 64  # tidak ada di allowlist -> 404, tetapi validasi & RBAC tetap diuji


def _series(n=12):
    return [
        {"month": f"2025-{m:02d}", "observation_status": "COMPLETE"}
        for m in range(1, n + 1)
    ]


def _qualifying():
    rows = []
    for m in range(1, 13):
        moment = datetime(2025, m, 10, tzinfo=timezone.utc).date()
        rows.append((moment, "ref-loyal", 1000.0 + m))
        rows.append((moment, "ref-unmapped", 200.0))
    return rows


@pytest.fixture
def client(monkeypatch):
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    ).execution_options(schema_translate_map=SQLITE_SCHEMA_TRANSLATE_MAP)
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    with factory.begin() as db:
        roles = {name: Role(name=name) for name in ROLES}
        db.add_all(roles.values())
        db.flush()
        db.add_all(
            [
                User(
                    email=f"{name}@example.com",
                    password_hash=hash_password("correct-horse-battery"),
                    roles=[role],
                )
                for name, role in roles.items()
            ]
        )

    def override_db():
        with factory() as session:
            yield session

    app.dependency_overrides[get_db] = override_db
    app.state.audit_session_factory = factory
    try:
        with TestClient(app) as test_client:
            headers = {}
            for name in ROLES:
                login = test_client.post(
                    "/auth/login",
                    json={
                        "email": f"{name}@example.com",
                        "password": "correct-horse-battery",
                    },
                )
                headers[name] = {
                    "Authorization": f"Bearer {login.json()['access_token']}"
                }
            yield test_client, headers
    finally:
        app.dependency_overrides.clear()
        del app.state.audit_session_factory
        engine.dispose()


def test_forecast_run_requires_allowed_role(client):
    test_client, headers = client
    body = {"source_batch_id": BATCH}
    assert test_client.post("/forecasts/revenue/runs", json=body).status_code == 401
    assert (
        test_client.post(
            "/forecasts/revenue/runs", json=body, headers=headers["operator"]
        ).status_code
        == 403
    )


def test_scenario_inputs_must_come_together(client):
    test_client, headers = client
    response = test_client.post(
        "/forecasts/revenue/runs",
        json={"source_batch_id": BATCH, "scenario": {"planned_audience_size": 500}},
        headers=headers["analyst"],
    )
    assert response.status_code == 422


def test_unallowlisted_batch_is_not_forecast(client):
    test_client, headers = client
    response = test_client.post(
        "/forecasts/revenue/runs",
        json={"source_batch_id": BATCH},
        headers=headers["admin"],
    )
    assert response.status_code == 404


def test_segment_breakdown_reconciles_and_separates_unmapped():
    qualifying = _qualifying()
    total = sum(value for _, _, value in qualifying)
    result = segment_breakdown(
        qualifying=qualifying,
        lifecycles={"ref-loyal": "LOYAL", "ref-unmapped": UNMAPPED},
        series=_series(),
        horizon_months=3,
        company_observed_total=total,
    )
    assert result["status"] == "AVAILABLE"
    assert result["reconciliation"]["matches_company_total"] is True
    assert result["unmapped_revenue"] == pytest.approx(200.0 * 12)
    loyal = next(item for item in result["items"] if item["segment"] == "LOYAL")
    assert loyal["status"] == "FORECASTED"
    assert len(loyal["projections"]) == 3
    assert all(item["segment"] != UNMAPPED for item in result["items"])


def test_segment_with_too_little_history_is_listed_as_excluded():
    qualifying = [(datetime(2025, 12, 1, tzinfo=timezone.utc).date(), "ref-new", 500.0)]
    result = segment_breakdown(
        qualifying=qualifying,
        lifecycles={"ref-new": "NEW"},
        series=_series(),
        horizon_months=3,
        company_observed_total=500.0,
    )
    item = next(item for item in result["items"] if item["segment"] == "NEW")
    assert item["status"] == "EXCLUDED_INSUFFICIENT_HISTORY"
    assert result["reconciliation"]["matches_company_total"] is True


def test_scenario_is_always_assumption_only_and_excluded_from_headline():
    scenario = build_scenario(
        monthly_history=[1000.0 + m for m in range(12)],
        horizon_months=3,
        planned_audience_size=100,
        assumed_incremental_revenue_per_customer=5000.0,
    )
    assert scenario["label"] == "ASSUMPTION_ONLY"
    assert scenario["excluded_from_headline"] is True
    assert scenario["inputs"]["cited_experiment"] is None
    assert scenario["status"] == "AVAILABLE"
    assert scenario["projection"]["incremental_total"] > 0


def test_scenario_with_no_history_is_not_fabricated():
    scenario = build_scenario(
        monthly_history=[],
        horizon_months=3,
        planned_audience_size=100,
        assumed_incremental_revenue_per_customer=5000.0,
    )
    assert scenario["status"] == "NOT_AVAILABLE"
    assert "projection" not in scenario
