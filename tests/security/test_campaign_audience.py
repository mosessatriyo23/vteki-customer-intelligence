"""Pratinjau audiens campaign (Item #7, FRD FR-CMP-002): invarian, alasan, dan RBAC.

Skor hanya boleh berasal dari run CHURN yang sudah ditinjau dan diberi izin pakai.
"""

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
from api.models import (
    GoldenCustomer,
    ModelPredictionRecord,
    ModelPredictionRun,
    RFMLifecycleSnapshot,
    Role,
    User,
)
from api.security import hash_password

ROLES = ("admin", "analyst", "campaign_manager", "operator")
NOW = datetime.now(timezone.utc)
RECENT = (NOW - timedelta(days=1)).isoformat()
EXPIRED = (NOW - timedelta(days=60)).isoformat()


def _gid(n: int) -> str:
    return f"00000000-0000-4000-8000-00000000000{n}"


@pytest.fixture
def ctx(monkeypatch):
    monkeypatch.delenv("APP_ENV", raising=False)
    monkeypatch.delenv("VERCEL_ENV", raising=False)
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


def _golden(factory, n, *, status="APPROVED"):
    with factory.begin() as db:
        db.add(
            GoldenCustomer(
                golden_customer_id=_gid(n),
                first_source_batch_id="b1",
                anchor_source_id=f"src-{n}",
                status=status,
            )
        )


def _segment(factory, n, lifecycle):
    with factory.begin() as db:
        db.add(
            RFMLifecycleSnapshot(
                golden_customer_id=_gid(n),
                cutoff_at=NOW - timedelta(days=1),
                identity_registry_version="reg-1",
                rule_version="rfm-v1",
                source_batch_id="b1",
                identity_status="APPROVED",
                frequency=3,
                monetary=100,
                r_score=3,
                f_score=3,
                m_score=3,
                rfm_code="333",
                tenure_days=200,
                transactions_60d=1,
                transactions_90d=1,
                revenue_90d=100,
                lifecycle=lifecycle,
            )
        )


def _run(factory, *, reviewed=True, usage=True, submitted=1, reviewer=2):
    with factory.begin() as db:
        run = ModelPredictionRun(
            model_version="churn-m1",
            feature_set_version="f1",
            label_version="l1",
            prediction_type="CHURN",
            producer_version="p1",
            manifest_hash="h" * 64,
            record_count=1,
            review_status="reviewed" if reviewed else "pending_review",
            manifest={},
            submitted_by=submitted,
            reviewed_by=reviewer if reviewed else None,
            usage_approved=usage,
        )
        db.add(run)
        db.flush()
        return run.id


def _score(factory, run_id, n, *, cutoff=RECENT, band="HIGH"):
    with factory.begin() as db:
        db.add(
            ModelPredictionRecord(
                run_id=run_id,
                customer_id=_gid(n),
                cutoff_at=cutoff,
                score=0.8,
                band=band,
                contract_status="CONTRACT_COMPLIANT",
                reason_codes=["RECENCY_LONG", "SPEND_DECLINE", "TENURE"],
                record_fingerprint="f" * 64,
                source_record={"is_simulated": True},
            )
        )


def _seed_mixed(factory):
    """Enam pelanggan dengan satu alasan pengecualian masing-masing (kecuali satu yang lolos)."""
    run = _run(factory)
    _golden(factory, 1)
    _segment(factory, 1, "LOYAL")
    _score(factory, run, 1, band="HIGH")  # lolos
    _golden(factory, 2)
    _segment(factory, 2, "ACTIVE")
    _score(factory, run, 2, band="LOW")  # BAND_NOT_SELECTED
    _golden(factory, 3, status="PROVISIONAL")
    _segment(factory, 3, "LOYAL")
    _score(factory, run, 3, band="HIGH")  # IDENTITY_NOT_APPROVED
    _golden(factory, 4)
    _segment(factory, 4, "LOYAL")  # tanpa skor -> NO_APPROVED_SCORE
    _golden(factory, 5)
    _segment(factory, 5, "LOYAL")
    _score(factory, run, 5, cutoff=EXPIRED, band="HIGH")  # SCORE_EXPIRED
    _golden(factory, 6)
    _segment(factory, 6, "CHURNED")
    _score(factory, run, 6, band="HIGH")  # LIFECYCLE_NOT_SELECTED (filter LOYAL)


def test_requires_authentication(ctx):
    client, _, _ = ctx
    assert client.get("/campaigns/audience-preview").status_code == 401


def test_campaign_manager_cannot_see_score_based_audience(ctx):
    client, factory, headers = ctx
    _seed_mixed(factory)
    response = client.get(
        "/campaigns/audience-preview", headers=headers["campaign_manager"]
    )
    assert response.status_code == 403


def test_operator_is_forbidden(ctx):
    client, _, headers = ctx
    assert (
        client.get(
            "/campaigns/audience-preview", headers=headers["operator"]
        ).status_code
        == 403
    )


def test_counts_reconcile_and_each_exclusion_has_one_reason(ctx):
    client, factory, headers = ctx
    _seed_mixed(factory)
    body = client.get(
        "/campaigns/audience-preview",
        params={"lifecycle": ["LOYAL", "ACTIVE"], "band": ["HIGH"]},
        headers=headers["analyst"],
    ).json()
    assert body["raw_count"] == 6
    assert body["removed_counts_by_reason"] == {
        "BAND_NOT_SELECTED": 1,
        "IDENTITY_NOT_APPROVED": 1,
        "LIFECYCLE_NOT_SELECTED": 1,
        "NO_APPROVED_SCORE": 1,
        "SCORE_EXPIRED": 1,
    }
    assert body["final_count"] == 1
    assert body["raw_count"] - sum(body["removed_counts_by_reason"].values()) == (
        body["final_count"]
    )
    assert body["included"][0]["golden_customer_id"] == _gid(1)
    assert body["included"][0]["reason_codes"] == [
        "RECENCY_LONG",
        "SPEND_DECLINE",
        "TENURE",
    ]
    assert body["label"] == "PREVIEW_ONLY"


def test_no_filters_keeps_every_scored_approved_customer(ctx):
    client, factory, headers = ctx
    _seed_mixed(factory)
    body = client.get("/campaigns/audience-preview", headers=headers["admin"]).json()
    # Tanpa filter: pelanggan 1, 2, dan 6 lolos (identitas APPROVED + skor valid).
    assert body["final_count"] == 3
    assert "LIFECYCLE_NOT_SELECTED" not in body["removed_counts_by_reason"]
    assert "BAND_NOT_SELECTED" not in body["removed_counts_by_reason"]


def test_scores_from_unreviewed_run_are_never_used(ctx):
    client, factory, headers = ctx
    run = _run(factory, reviewed=False)
    _golden(factory, 1)
    _segment(factory, 1, "LOYAL")
    _score(factory, run, 1)
    body = client.get("/campaigns/audience-preview", headers=headers["admin"]).json()
    assert body["final_count"] == 0
    assert body["removed_counts_by_reason"] == {"NO_APPROVED_SCORE": 1}


def test_self_reviewed_run_is_not_an_approved_score(ctx):
    client, factory, headers = ctx
    run = _run(factory, submitted=1, reviewer=1)
    _golden(factory, 1)
    _segment(factory, 1, "LOYAL")
    _score(factory, run, 1)
    body = client.get("/campaigns/audience-preview", headers=headers["analyst"]).json()
    assert body["final_count"] == 0


def test_run_without_usage_permission_is_not_used(ctx):
    client, factory, headers = ctx
    run = _run(factory, usage=None)
    _golden(factory, 1)
    _segment(factory, 1, "LOYAL")
    _score(factory, run, 1)
    body = client.get("/campaigns/audience-preview", headers=headers["admin"]).json()
    assert body["final_count"] == 0


def test_unknown_filter_values_are_rejected(ctx):
    client, _, headers = ctx
    assert (
        client.get(
            "/campaigns/audience-preview",
            params={"lifecycle": ["NOT_A_STAGE"]},
            headers=headers["admin"],
        ).status_code
        == 422
    )
    assert (
        client.get(
            "/campaigns/audience-preview",
            params={"band": ["EXTREME"]},
            headers=headers["admin"],
        ).status_code
        == 422
    )


def test_limit_truncates_rows_but_not_counts(ctx):
    client, factory, headers = ctx
    run = _run(factory)
    for n in range(1, 4):
        _golden(factory, n)
        _segment(factory, n, "LOYAL")
        _score(factory, run, n)
    body = client.get(
        "/campaigns/audience-preview",
        params={"limit": 1},
        headers=headers["admin"],
    ).json()
    assert body["final_count"] == 3
    assert len(body["included"]) == 1
    assert body["included_truncated"] is True
