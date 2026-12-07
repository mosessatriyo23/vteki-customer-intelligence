"""Loader komplain/eligibility/suitability, retention demo, dan endpoint forecast (Iterasi 2)."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, insert
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from api.database import SQLITE_SCHEMA_TRANSLATE_MAP, Base
from api.decision_inputs import (
    load_complaint_tickets,
    load_eligibility_profile,
    load_product_suitability,
)
from api.forecasts import build_forecast_response
from api.models import SourceIdentityMapping
from api.synthetic_feed import synthetic_feed_enabled
from services.data.ingestion.source_tables import SOURCE_TABLES
from services.data.models.business_clv import demo_retention_factor
from services.decision.policy.suppression import ComplaintStatus

CUTOFF = datetime(2026, 12, 1, tzinfo=timezone.utc)
BATCH = "batch-iter2"


@pytest.fixture
def db():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    ).execution_options(schema_translate_map=SQLITE_SCHEMA_TRANSLATE_MAP)
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine, expire_on_commit=False)()
    try:
        yield session
    finally:
        session.close()


def _map(db, golden_id: str, source_id: str) -> None:
    db.execute(
        insert(SourceIdentityMapping),
        [
            {
                "source_customer_id": source_id,
                "golden_customer_id": golden_id,
                "registry_version": "test-registry",
                "source_batch_id": BATCH,
                "assignment_type": "EXACT",
                "assigned_at": CUTOFF,
            }
        ],
    )


def _case(db, case_id, source_id, severity, status, closed_at=None) -> None:
    db.execute(
        insert(SOURCE_TABLES["service_cases"]),
        [
            {
                "source_case_id": case_id,
                "source_customer_ref": source_id,
                "category": "PRODUCT",
                "severity": severity,
                "status": status,
                "opened_at": CUTOFF - timedelta(days=5),
                "closed_at": closed_at,
                "resolution_code": None,
                "source_batch_id": BATCH,
                "created_at": CUTOFF,
            }
        ],
    )


def test_complaint_loader_none_without_mapping(db):
    assert load_complaint_tickets(db, golden_ref=str(uuid4()), cutoff=CUTOFF) is None


def test_complaint_loader_empty_list_when_connected_and_no_cases(db):
    golden_id = str(uuid4())
    _map(db, golden_id, "CRM-C-0")
    db.commit()
    assert load_complaint_tickets(db, golden_ref=golden_id, cutoff=CUTOFF) == []


def test_complaint_loader_maps_severe_open_and_mild_open(db):
    golden_id = str(uuid4())
    _map(db, golden_id, "CRM-C-1")
    _case(db, "CASE-1", "CRM-C-1", "SEVERE", "OPEN")
    _case(db, "CASE-2", "CRM-C-1", "LOW", "IN_PROGRESS")
    db.commit()

    tickets = load_complaint_tickets(db, golden_ref=golden_id, cutoff=CUTOFF)

    assert tickets is not None
    statuses = {t.ticket_id: t.status for t in tickets}
    assert statuses["CASE-1"] == ComplaintStatus.OPEN_SEVERE
    assert statuses["CASE-2"] == ComplaintStatus.OPEN_MILD


def test_complaint_loader_resolved_case_is_not_active(db):
    golden_id = str(uuid4())
    _map(db, golden_id, "CRM-C-2")
    _case(
        db,
        "CASE-3",
        "CRM-C-2",
        "HIGH",
        "RESOLVED",
        closed_at=CUTOFF - timedelta(days=1),
    )
    db.commit()

    tickets = load_complaint_tickets(db, golden_ref=golden_id, cutoff=CUTOFF)

    assert tickets is not None and len(tickets) == 1
    assert tickets[0].status == ComplaintStatus.RESOLVED


def test_eligibility_loader_reads_tenure_and_active_membership(db):
    golden_id = str(uuid4())
    _map(db, golden_id, "CRM-E-1")
    db.execute(
        insert(SOURCE_TABLES["crm_customers"]),
        [
            {
                "crm_customer_id": "CRM-E-1",
                "full_name": "Pelanggan Uji",
                "phone_raw": None,
                "email_raw": None,
                "birth_month": "05",
                "gender": "F",
                "city": "Jakarta",
                "member_code": "M-1",
                "membership_tier": "GOLD",
                "join_date": date(2026, 12, 1) - timedelta(days=100),
                "status": "ACTIVE",
                "source_updated_at": CUTOFF,
                "created_at": CUTOFF,
                "source_batch_id": BATCH,
                "preferred_branch_code": "BR-01",
            }
        ],
    )
    db.execute(
        insert(SOURCE_TABLES["membership_events"]),
        [
            {
                "event_id": "EV-1",
                "source_customer_ref": "CRM-E-1",
                "member_code": "M-1",
                "event_type": "JOIN",
                "occurred_at": CUTOFF - timedelta(days=100),
                "period_start": CUTOFF - timedelta(days=100),
                "expires_at": CUTOFF + timedelta(days=60),
                "membership_tier": "GOLD",
                "previous_event_id": None,
                "source_batch_id": BATCH,
                "created_at": CUTOFF,
            }
        ],
    )
    db.commit()

    profile = load_eligibility_profile(db, golden_ref=golden_id, cutoff=CUTOFF)

    assert profile is not None
    assert profile.tenure_days == 100
    assert profile.has_active_membership is True
    assert profile.membership_days_remaining == 60
    assert profile.days_until_replenishment is None
    assert profile.purchased_categories == []


def test_eligibility_loader_none_without_source(db):
    assert load_eligibility_profile(db, golden_ref=str(uuid4()), cutoff=CUTOFF) is None


def test_product_suitability_stays_none_until_mapping_is_approved(db):
    assert load_product_suitability(db, golden_ref=str(uuid4())) is None


def test_demo_retention_factor_only_inside_demo_gate():
    assert demo_retention_factor("ACTIVE", demo_enabled=False) is None
    result = demo_retention_factor("ACTIVE", demo_enabled=True)
    assert result is not None
    assert result["retention_factor"] == 0.75
    assert result["provenance"] == "DEMO_ASSUMPTION"
    assert result["label"] == "asumsi demo, bukan hasil kalibrasi"
    assert demo_retention_factor("UNKNOWN_SEGMENT", demo_enabled=True) is None


def test_demo_alias_flag_opens_gate_outside_production():
    assert synthetic_feed_enabled(env={"VTEKI_ALLOW_SYNTHETIC_DEMO": "true"}) is True
    assert (
        synthetic_feed_enabled(
            env={"VTEKI_ALLOW_SYNTHETIC_DEMO": "true", "VERCEL_ENV": "production"}
        )
        is False
    )


def test_forecast_awaits_outcomes_without_measurements():
    body = build_forecast_response(computed_measurements=0)
    assert body["status"] == "AWAITING_OUTCOMES"
    assert body["label"] == "ASSUMPTION_ONLY"
    assert body["scenarios"] is None
    assert body["horizons_months"] == [1, 2, 3]
