"""Campaign nudge preview/save from real DB inputs (FR-NDG, ADR-11): RBAC + fail-closed."""

import os
from datetime import datetime, timedelta, timezone

os.environ["JWT_SECRET"] = "test-only-secret-that-is-long-enough-for-hmac"
os.environ["DATABASE_URL"] = "sqlite://"

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, insert, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from api.database import SQLITE_SCHEMA_TRANSLATE_MAP, Base, get_db
from api.main import app
from api.models import (
    AuditEvent,
    Campaign,
    Customer,
    GoldenCustomer,
    NBADecision,
    Role,
    SourceIdentityMapping,
    User,
)
from api.security import hash_password
from services.data.ingestion.source_tables import SOURCE_TABLES

GOLDEN = "11111111-2222-3333-4444-555555555555"
SOURCE = "crm-src-1"
NOW = datetime.now(timezone.utc)
ROLES = ("admin", "analyst", "campaign_manager", "operator")


@pytest.fixture
def ctx(monkeypatch):
    monkeypatch.setenv("VTEKI_DEMO_SYNTHETIC_FEED", "true")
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
        db.add(
            GoldenCustomer(
                golden_customer_id=GOLDEN,
                first_source_batch_id="batch-1",
                anchor_source_id=SOURCE,
                status="APPROVED",
            )
        )
        db.flush()
        db.add(
            SourceIdentityMapping(
                source_customer_id=SOURCE,
                golden_customer_id=GOLDEN,
                registry_version="reg-1",
                source_batch_id="batch-1",
                assignment_type="NEW",
                assigned_at=NOW,
            )
        )
        customer = Customer(
            customer_code=SOURCE,
            full_name="Wahyu Putra",
            email="",
            segment="ACTIVE",
            source_type="generator",
            golden_customer_id=GOLDEN,
        )
        db.add(customer)
        db.flush()
        decision = NBADecision(
            customer_id=customer.id, recommended_action="EDUCATION", rationale={}
        )
        db.add(decision)
        db.flush()
        campaign = Campaign(
            name="Nudge test",
            target_segment="ACTIVE",
            channel="email_sim",
            ab_test_ratio=50,
            status="Draft",
            nba_decision_id=decision.id,
            target_customer_id=customer.id,
        )
        db.add(campaign)
        db.flush()
        campaign_id = campaign.id
        db.execute(
            insert(SOURCE_TABLES["crm_customers"]),
            [
                {
                    "crm_customer_id": SOURCE,
                    "full_name": "Wahyu Putra",
                    "birth_month": 2,
                    "gender": "M",
                    "city": "Malang",
                    "join_date": (NOW - timedelta(days=200)).date(),
                    "preferred_branch_code": "BR-12",
                    "status": "ACTIVE",
                    "source_updated_at": NOW,
                    "source_batch_id": "batch-1",
                    "created_at": NOW,
                }
            ],
        )
        db.execute(
            insert(SOURCE_TABLES["branches"]),
            [
                {
                    "branch_code": "BR-12",
                    "branch_name": "Malang Kota",
                    "city": "Malang",
                    "region": "Jatim",
                    "active_flag": True,
                    "source_batch_id": "batch-1",
                    "created_at": NOW,
                }
            ],
        )
        db.execute(
            insert(SOURCE_TABLES["catalogue_items"]),
            [
                {
                    "item_code": "SVC-1",
                    "item_type": "SERVICE",
                    "name": "Layanan",
                    "category": "HAIR_CARE",
                    "subcategory": "CUT",
                    "list_price": 100000,
                    "availability_flag": True,
                    "suitability_flags": {},
                    "approved_facts": {},
                    "status": "ACTIVE",
                    "source_batch_id": "batch-1",
                    "created_at": NOW,
                }
            ],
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
                headers[name] = {
                    "Authorization": f"Bearer {login.json()['access_token']}"
                }
            yield client, factory, campaign_id, headers
    finally:
        app.dependency_overrides.clear()
        del app.state.audit_session_factory
        engine.dispose()


def _consent(factory, state: str) -> None:
    with factory.begin() as db:
        db.execute(
            insert(SOURCE_TABLES["consent_events"]),
            [
                {
                    "source_consent_id": f"c-{state}",
                    "source_customer_ref": SOURCE,
                    "purpose": "MARKETING",
                    "channel_code": "EMAIL",
                    "state": state,
                    "captured_at": NOW - timedelta(days=10),
                    "expires_at": NOW + timedelta(days=300),
                    "capture_source": "TEST",
                    "source_batch_id": "batch-1",
                    "created_at": NOW,
                }
            ],
        )


def _preview(client, campaign_id, headers):
    return client.post(f"/campaigns/{campaign_id}/nudge-preview", headers=headers)


@pytest.mark.parametrize("role", ["analyst", "operator"])
def test_only_campaign_managers_can_preview_or_save(ctx, role):
    client, _, campaign_id, headers = ctx
    assert _preview(client, campaign_id, headers[role]).status_code == 403
    response = client.post(
        f"/campaigns/{campaign_id}/nudge-draft", headers=headers[role]
    )
    assert response.status_code == 403


def test_unknown_campaign_is_404(ctx):
    client, _, _, headers = ctx
    assert _preview(client, 999, headers["admin"]).status_code == 404


def test_missing_consent_fails_closed(ctx):
    client, _, campaign_id, headers = ctx
    body = _preview(client, campaign_id, headers["campaign_manager"]).json()
    assert body["status"] == "BLOCKED"
    assert body["reason"] == "CONSENT_UNAVAILABLE"
    assert body["body"] is None


def test_consent_closed_when_demo_gate_off(ctx, monkeypatch):
    client, factory, campaign_id, headers = ctx
    _consent(factory, "OPT_IN")
    monkeypatch.setenv("VTEKI_DEMO_SYNTHETIC_FEED", "false")
    body = _preview(client, campaign_id, headers["admin"]).json()
    assert body["reason"] == "CONSENT_UNAVAILABLE"


def test_opted_out_channel_is_blocked(ctx):
    client, factory, campaign_id, headers = ctx
    _consent(factory, "OPT_OUT")
    body = _preview(client, campaign_id, headers["admin"]).json()
    assert body["status"] == "BLOCKED"
    assert body["reason"] == "CHANNEL_NOT_CONSENTED"


def test_preview_generates_template_draft_from_db_facts(ctx):
    client, factory, campaign_id, headers = ctx
    _consent(factory, "OPT_IN")
    body = _preview(client, campaign_id, headers["campaign_manager"]).json()
    assert body["status"] == "GENERATED_DRAFT"
    assert body["action_id"] == "EDUCATION"
    assert body["variables_used"] == {
        "first_name": "Wahyu",
        "preferred_branch": "Malang Kota",
    }
    assert "Wahyu" in body["body"] and "Malang Kota" in body["body"]
    assert body["requires_human_approval"] is True
    assert body["inputs"]["consent"] == "available"
    assert body["inputs"]["prediction_reason"] == "NO_APPROVED_RUN"
    with factory() as db:
        assert db.get(Campaign, campaign_id).message_draft is None  # preview only


def test_save_stores_draft_with_audit_and_keeps_campaign_draft(ctx):
    client, factory, campaign_id, headers = ctx
    _consent(factory, "OPT_IN")
    response = client.post(
        f"/campaigns/{campaign_id}/nudge-draft", headers=headers["admin"]
    )
    assert response.status_code == 200
    body = response.json()
    assert body["saved"] is True
    assert body["campaign_status"] == "Draft"
    with factory() as db:
        campaign = db.get(Campaign, campaign_id)
        assert campaign.message_draft == body["body"]
        assert campaign.approved_by is None
        events = db.scalars(
            select(AuditEvent.event_type).where(
                AuditEvent.event_type == "campaign.nudge_drafted"
            )
        ).all()
        assert events == ["campaign.nudge_drafted"]


def test_save_refuses_blocked_draft_and_non_draft_campaign(ctx):
    client, factory, campaign_id, headers = ctx
    blocked = client.post(
        f"/campaigns/{campaign_id}/nudge-draft", headers=headers["admin"]
    )
    assert blocked.status_code == 409
    assert blocked.json()["detail"] == "Nudge draft blocked: CONSENT_UNAVAILABLE"
    with factory.begin() as db:
        db.get(Campaign, campaign_id).status = "PendingApproval"
    _consent(factory, "OPT_IN")
    response = client.post(
        f"/campaigns/{campaign_id}/nudge-draft", headers=headers["admin"]
    )
    assert response.status_code == 409


def test_campaign_without_nba_has_honest_reason(ctx):
    client, factory, _, headers = ctx
    with factory.begin() as db:
        plain = Campaign(
            name="Segment only",
            target_segment="ACTIVE",
            channel="email_sim",
            ab_test_ratio=50,
            status="Draft",
        )
        db.add(plain)
        db.flush()
        plain_id = plain.id
    body = _preview(client, plain_id, headers["admin"]).json()
    assert body["reason"] == "NO_NBA_DECISION"
