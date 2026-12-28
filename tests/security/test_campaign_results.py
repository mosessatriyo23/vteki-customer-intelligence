"""Outcome nyata dan hasil kampanye (Item #8, FR-ATR-001/002): RBAC, idempotensi, dan kejujuran."""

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
from api.models import Campaign, CampaignContactHistory, Role, User
from api.security import hash_password

ROLES = ("admin", "analyst", "campaign_manager", "operator")
NOW = datetime.now(timezone.utc).replace(microsecond=0)
CUST_A = "00000000-0000-4000-8000-0000000000aa"
CUST_B = "00000000-0000-4000-8000-0000000000bb"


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
        draft = Campaign(
            name="Draf", target_segment="LOYAL", channel="email_sim", status="Draft"
        )
        live = Campaign(
            name="Aktif", target_segment="LOYAL", channel="email_sim", status="Active"
        )
        db.add_all([draft, live])
        db.flush()
        db.add(
            CampaignContactHistory(
                execution_job_id=1,
                campaign_id=live.id,
                customer_id=1,
                customer_ref=CUST_A,
                action_id="EDUCATION",
                channel="email_sim",
                sent_at=NOW - timedelta(days=3),
            )
        )
        ids = {"draft": draft.id, "live": live.id}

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
            yield client, headers, ids
    finally:
        app.dependency_overrides.clear()
        del app.state.audit_session_factory
        engine.dispose()


def _outcome(oid, customer, *, gross=100000.0, refund=0.0, when=None):
    return {
        "outcome_id": oid,
        "customer_ref": customer,
        "conversion_type": "PURCHASE",
        "occurred_at": (when or NOW).isoformat(),
        "gross_revenue": gross,
        "refund_amount": refund,
    }


def test_outcomes_require_a_launched_campaign(ctx):
    client, headers, ids = ctx
    response = client.post(
        f"/campaigns/{ids['draft']}/outcomes",
        json={"outcomes": [_outcome("o-1", CUST_A)]},
        headers=headers["admin"],
    )
    assert response.status_code == 409


def test_outcome_recording_is_idempotent(ctx):
    client, headers, ids = ctx
    body = {
        "outcomes": [_outcome("o-1", CUST_A), _outcome("o-2", CUST_B, gross=50000.0)]
    }
    first = client.post(
        f"/campaigns/{ids['live']}/outcomes", json=body, headers=headers["admin"]
    )
    assert first.status_code == 201
    assert first.json() == {
        "campaign_id": ids["live"],
        "inserted": 2,
        "duplicates_skipped": 0,
    }
    again = client.post(
        f"/campaigns/{ids['live']}/outcomes", json=body, headers=headers["analyst"]
    )
    assert again.json()["inserted"] == 0
    assert again.json()["duplicates_skipped"] == 2


def test_invalid_outcomes_are_rejected(ctx):
    client, headers, ids = ctx
    refund_too_big = _outcome("o-x", CUST_A, gross=100.0, refund=200.0)
    naive = dict(_outcome("o-y", CUST_A), occurred_at="2026-12-01T10:00:00")
    for bad, status in ((refund_too_big, 409), (naive, 422)):
        response = client.post(
            f"/campaigns/{ids['live']}/outcomes",
            json={"outcomes": [bad]},
            headers=headers["admin"],
        )
        assert response.status_code == status


def test_campaign_manager_cannot_record_and_operator_cannot_read(ctx):
    client, headers, ids = ctx
    assert (
        client.post(
            f"/campaigns/{ids['live']}/outcomes",
            json={"outcomes": [_outcome("o-1", CUST_A)]},
            headers=headers["campaign_manager"],
        ).status_code
        == 403
    )
    assert (
        client.get(
            f"/campaigns/{ids['live']}/results", headers=headers["operator"]
        ).status_code
        == 403
    )


def test_no_outcomes_is_awaiting_not_zero(ctx):
    client, headers, ids = ctx
    body = client.get(
        f"/campaigns/{ids['live']}/results", headers=headers["analyst"]
    ).json()
    assert body["status"] == "AWAITING_OUTCOMES"
    assert body["observed"] is None
    assert body["incremental"]["status"] == "UNAVAILABLE"


def test_observed_attribution_and_incremental_never_fabricated(ctx):
    client, headers, ids = ctx
    client.post(
        f"/campaigns/{ids['live']}/outcomes",
        json={
            "outcomes": [
                _outcome("o-1", CUST_A, gross=100000.0, refund=10000.0),
                _outcome("o-2", CUST_B, gross=50000.0),
            ]
        },
        headers=headers["admin"],
    )
    body = client.get(
        f"/campaigns/{ids['live']}/results", headers=headers["campaign_manager"]
    ).json()
    assert body["status"] == "OBSERVED_ONLY"
    observed = body["observed"]
    assert observed["conversions"] == 2
    assert observed["gross_revenue"] == pytest.approx(150000.0)
    assert observed["refund_adjusted_revenue"] == pytest.approx(140000.0)
    assert (
        observed["attributed_conversions"] == 1
    )  # hanya CUST_A yang punya kontak sebelum beli
    assert observed["unattributed_conversions"] == 1
    assert observed["attribution_model"] == "LAST_TOUCH"
    assert body["incremental"]["status"] == "UNAVAILABLE"
    assert "bukan dampak" in observed["label"]
