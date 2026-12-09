"""Gerbang feed consent sintetis (VTEKI_DEMO_SYNTHETIC_FEED) dan loader K-10."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, insert
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from api.database import SQLITE_SCHEMA_TRANSLATE_MAP, Base
from api.decision_inputs import load_customer_consent_doc
from api.models import SourceIdentityMapping
from api.synthetic_feed import SIMULATED_LABEL, synthetic_feed_enabled
from services.data.ingestion.source_tables import SOURCE_TABLES
from services.decision.policy.suppression import CustomerConsent

CAPTURED = datetime(2026, 11, 1, 9, 0, tzinfo=timezone.utc)
CUTOFF = datetime(2026, 12, 1, tzinfo=timezone.utc)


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
                "source_batch_id": "batch-test",
                "assignment_type": "EXACT",
                "assigned_at": CAPTURED,
            }
        ],
    )


def _consent(db, source_id: str, channel: str, state: str, suffix: str) -> None:
    db.execute(
        insert(SOURCE_TABLES["consent_events"]),
        [
            {
                "source_consent_id": f"{source_id}-{suffix}",
                "source_customer_ref": source_id,
                "purpose": "MARKETING",
                "channel_code": channel,
                "state": state,
                "captured_at": CAPTURED,
                "expires_at": CAPTURED + timedelta(days=365),
                "capture_source": "TEST",
                "source_batch_id": "batch-test",
                "created_at": CAPTURED,
            }
        ],
    )


ON = {"VTEKI_DEMO_SYNTHETIC_FEED": "true"}


def test_gate_closed_by_default_and_open_only_for_explicit_true():
    assert synthetic_feed_enabled(env={}) is False
    assert synthetic_feed_enabled(env={"VTEKI_DEMO_SYNTHETIC_FEED": "false"}) is False
    assert synthetic_feed_enabled(env={"VTEKI_DEMO_SYNTHETIC_FEED": "1"}) is False
    assert synthetic_feed_enabled(env=ON) is True


@pytest.mark.parametrize(
    "production_env",
    [
        {"APP_ENV": "production"},
        {"VERCEL_ENV": "production"},
        {"APP_ENV": "PRODUCTION"},
    ],
)
def test_gate_is_always_closed_in_production(production_env):
    env = {**ON, **production_env}
    assert synthetic_feed_enabled(env=env) is False


OVERRIDE = {"VTEKI_ALLOW_SYNTHETIC_DEMO_IN_PRODUCTION": "true"}


@pytest.mark.parametrize(
    "production_env", [{"APP_ENV": "production"}, {"VERCEL_ENV": "production"}]
)
def test_owner_override_opens_gate_in_production_only_with_demo_flag(production_env):
    assert synthetic_feed_enabled(env={**ON, **production_env, **OVERRIDE}) is True
    assert (
        synthetic_feed_enabled(
            env={"VTEKI_ALLOW_SYNTHETIC_DEMO": "true", **production_env, **OVERRIDE}
        )
        is True
    )
    # The override alone never opens the gate.
    assert synthetic_feed_enabled(env={**production_env, **OVERRIDE}) is False
    assert synthetic_feed_enabled(env=OVERRIDE) is False


@pytest.mark.parametrize("value", ["", "false", "1", "yes", "TRUE "])
def test_override_requires_explicit_true(value):
    env = {**ON, "VERCEL_ENV": "production", PRODUCTION_OVERRIDE: value}
    expected = value.strip().lower() == "true"
    assert synthetic_feed_enabled(env=env) is expected


PRODUCTION_OVERRIDE = "VTEKI_ALLOW_SYNTHETIC_DEMO_IN_PRODUCTION"


def test_loader_returns_simulated_k10_document_when_gate_open(db):
    golden_id = str(uuid4())
    _map(db, golden_id, "CRM-SYN-1")
    _consent(db, "CRM-SYN-1", "EMAIL", "OPT_IN", "e")
    db.commit()

    doc = load_customer_consent_doc(db, golden_ref=golden_id, cutoff=CUTOFF, env=ON)

    assert doc is not None
    assert doc["is_simulated"] is True
    assert doc["simulated_label"] == SIMULATED_LABEL
    consent = CustomerConsent.from_k10(doc, now=CUTOFF)
    assert consent.email_opt_in is True
    assert consent.push_opt_in is False  # no PUSH row: unknown channel is blocked


def test_loader_blocks_channel_after_opt_out(db):
    golden_id = str(uuid4())
    _map(db, golden_id, "CRM-SYN-2")
    _consent(db, "CRM-SYN-2", "EMAIL", "OPT_OUT", "o")
    db.commit()

    doc = load_customer_consent_doc(db, golden_ref=golden_id, cutoff=CUTOFF, env=ON)

    assert doc is not None
    assert CustomerConsent.from_k10(doc, now=CUTOFF).email_opt_in is False


def test_loader_returns_none_when_gate_closed(db):
    golden_id = str(uuid4())
    _map(db, golden_id, "CRM-SYN-3")
    _consent(db, "CRM-SYN-3", "EMAIL", "OPT_IN", "e")
    db.commit()

    assert (
        load_customer_consent_doc(db, golden_ref=golden_id, cutoff=CUTOFF, env={})
        is None
    )


def test_loader_returns_none_in_production_even_with_flag(db):
    golden_id = str(uuid4())
    _map(db, golden_id, "CRM-SYN-4")
    _consent(db, "CRM-SYN-4", "EMAIL", "OPT_IN", "e")
    db.commit()

    env = {**ON, "APP_ENV": "production"}
    assert (
        load_customer_consent_doc(db, golden_ref=golden_id, cutoff=CUTOFF, env=env)
        is None
    )


def test_loader_returns_none_without_exact_mapping_or_rows(db):
    golden_id = str(uuid4())
    # No mapping at all: fail-closed.
    assert (
        load_customer_consent_doc(db, golden_ref=golden_id, cutoff=CUTOFF, env=ON)
        is None
    )
    # Mapping but no consent rows: feed treated as unavailable, not as "opted in".
    _map(db, golden_id, "CRM-SYN-5")
    db.commit()
    assert (
        load_customer_consent_doc(db, golden_ref=golden_id, cutoff=CUTOFF, env=ON)
        is None
    )
