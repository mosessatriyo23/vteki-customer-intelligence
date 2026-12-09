"""Latest approved CHURN prediction on Customer 360 (FR-C360-001): RBAC + NOT_SCORED."""

import os
from datetime import datetime, timedelta, timezone

os.environ["JWT_SECRET"] = "test-only-secret-that-is-long-enough-for-hmac"
os.environ["DATABASE_URL"] = "sqlite://"

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from api.database import SQLITE_SCHEMA_TRANSLATE_MAP, Base, get_db
from api.main import app
from api.models import ModelPredictionRecord, ModelPredictionRun, Role, User
from api.security import hash_password

GOLDEN = "0001c67e-2e79-5a97-958f-4e96b76bf7e9"
ROLES = ("admin", "analyst", "campaign_manager", "operator")


def _fresh_cutoff(days_ago: int) -> str:
    moment = datetime.now(timezone.utc) - timedelta(days=days_ago)
    return moment.replace(microsecond=0).isoformat()


@pytest.fixture
def ctx():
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
        with TestClient(app) as client:
            headers = {}
            for name in ROLES:
                login = client.post(
                    "/auth/login",
                    json={
                        "email": f"{name}@example.com",
                        "password": "correct-horse-battery",
                    },
                )
                assert login.status_code == 200
                headers[name] = {
                    "Authorization": f"Bearer {login.json()['access_token']}"
                }
            yield client, factory, headers
    finally:
        app.dependency_overrides.clear()
        del app.state.audit_session_factory
        engine.dispose()


def _run(factory, *, reviewed=True, usage=True, ptype="CHURN", version="m-1"):
    with factory.begin() as db:
        run = ModelPredictionRun(
            model_version=version,
            feature_set_version="f1",
            label_version="l1",
            prediction_type=ptype,
            producer_version="p1",
            manifest_hash="h" * 64,
            record_count=1,
            review_status="reviewed" if reviewed else "pending_review",
            manifest={},
            submitted_by=1,
            reviewed_by=2 if reviewed else None,
            usage_approved=usage,
        )
        db.add(run)
        db.flush()
        return run.id


def _record(factory, run_id, *, cutoff, customer=GOLDEN, score=0.71, source=None):
    with factory.begin() as db:
        db.add(
            ModelPredictionRecord(
                run_id=run_id,
                customer_id=customer,
                cutoff_at=cutoff,
                score=score,
                band="HIGH",
                contract_status="SCHEMA_PARTIAL",
                reason_codes=[{"code": "PURCHASE_FREQUENCY_90D"}, "TENURE"],
                record_fingerprint="f" * 64,
                source_record=source or {},
            )
        )


def _get(client, headers):
    return client.get(f"/customers/golden/{GOLDEN}/latest-prediction", headers=headers)


def test_requires_authentication(ctx):
    client, _, _ = ctx
    assert _get(client, {}).status_code == 401


def test_no_approved_run(ctx):
    client, factory, headers = ctx
    run_id = _run(factory, usage=None)
    _record(factory, run_id, cutoff=_fresh_cutoff(1))
    body = _get(client, headers["analyst"]).json()
    assert body == {
        "golden_customer_id": GOLDEN,
        "status": "NOT_SCORED",
        "reason": "NO_APPROVED_RUN",
    }


def test_unreviewed_or_non_churn_runs_do_not_count(ctx):
    client, factory, headers = ctx
    _record(factory, _run(factory, reviewed=False), cutoff=_fresh_cutoff(1))
    _record(factory, _run(factory, ptype="CLV"), cutoff=_fresh_cutoff(1))
    assert _get(client, headers["admin"]).json()["reason"] == "NO_APPROVED_RUN"


def test_not_in_run(ctx):
    client, factory, headers = ctx
    run_id = _run(factory)
    _record(factory, run_id, cutoff=_fresh_cutoff(1), customer="other-golden")
    body = _get(client, headers["admin"]).json()
    assert body["status"] == "NOT_SCORED"
    assert body["reason"] == "NOT_IN_RUN"


def test_expired_after_cutoff_plus_30_days(ctx):
    client, factory, headers = ctx
    cutoff = _fresh_cutoff(31)
    _record(factory, _run(factory), cutoff=cutoff)
    body = _get(client, headers["admin"]).json()
    assert body["status"] == "NOT_SCORED"
    assert body["reason"] == "EXPIRED"
    assert body["cutoff_at"] == cutoff
    expected = datetime.fromisoformat(cutoff) + timedelta(days=30)
    assert datetime.fromisoformat(body["valid_until"]) == expected
    assert "churn_score" not in body


def test_scored_returns_score_band_reasons_and_optional_fields(ctx):
    client, factory, headers = ctx
    cutoff = _fresh_cutoff(2)
    source = {
        "propensity_purchase": 0.42,
        "propensity_renew": 0.17,
        "clv_amount": 1250000,
        "clv_tier": "GOLD",
        "clv_tier_frd": "BRONZE",
        "clv_horizon_months": 12,
        "clv_method_version": "frd-clv-dev-1",
        "lifecycle_stage": "ACTIVE",
        "calibration_version": None,
        "reason_display": {"reasons": [{"text": "Frekuensi turun."}]},
    }
    # An unapproved newer run must not hide the approved one.
    _record(factory, _run(factory), cutoff=cutoff, source=source)
    _record(factory, _run(factory, usage=False), cutoff=_fresh_cutoff(0), score=0.1)
    body = _get(client, headers["analyst"]).json()
    assert body["status"] == "SCORED"
    assert body["churn_score"] == pytest.approx(0.71)
    assert body["churn_band"] == "HIGH"
    assert body["reason_codes"] == ["PURCHASE_FREQUENCY_90D", "TENURE"]
    assert body["reason_texts"] == ["Frekuensi turun."]
    assert body["model_version"] == "m-1"
    assert body["cutoff_at"] == cutoff
    assert body["propensity_purchase"] == pytest.approx(0.42)
    assert body["propensity_renew"] == pytest.approx(0.17)
    assert body["clv_amount"] == 1250000
    assert body["clv_tier_frd"] == "BRONZE"
    assert body["clv_fields"]["clv_horizon_months"] == 12
    assert body["clv_fields"]["clv_method_version"] == "frd-clv-dev-1"
    assert body["calibration_version"] is None


def test_scored_without_optional_fields_returns_nulls(ctx):
    client, factory, headers = ctx
    _record(factory, _run(factory), cutoff=_fresh_cutoff(1))
    body = _get(client, headers["admin"]).json()
    assert body["status"] == "SCORED"
    assert body["propensity_purchase"] is None
    assert body["clv_tier_frd"] is None
    assert body["clv_fields"] == {}


@pytest.mark.parametrize("role", ["campaign_manager", "operator"])
def test_roles_without_model_access_get_restricted_state(ctx, role):
    client, factory, headers = ctx
    _record(factory, _run(factory), cutoff=_fresh_cutoff(1))
    response = _get(client, headers[role])
    assert response.status_code == 200
    assert response.json() == {
        "golden_customer_id": GOLDEN,
        "status": "RESTRICTED",
        "reason": "INSUFFICIENT_ROLE",
    }
    batch = client.get(
        "/customers/golden/latest-predictions",
        params={"golden_id": [GOLDEN]},
        headers=headers[role],
    )
    assert batch.json() == [response.json()]


def test_batch_endpoint_returns_state_per_id(ctx):
    client, factory, headers = ctx
    _record(factory, _run(factory), cutoff=_fresh_cutoff(1))
    response = client.get(
        "/customers/golden/latest-predictions",
        params={"golden_id": [GOLDEN, "missing-golden", GOLDEN]},
        headers=headers["admin"],
    )
    assert response.status_code == 200
    states = response.json()
    assert [item["golden_customer_id"] for item in states] == [
        GOLDEN,
        "missing-golden",
    ]
    assert states[0]["status"] == "SCORED"
    assert states[1]["reason"] == "NOT_IN_RUN"


def test_batch_endpoint_rejects_bad_ids(ctx):
    client, _, headers = ctx
    response = client.get(
        "/customers/golden/latest-predictions",
        params={"golden_id": ["bad id!"]},
        headers=headers["admin"],
    )
    assert response.status_code == 422
