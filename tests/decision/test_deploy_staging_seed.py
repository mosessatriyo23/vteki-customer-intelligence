"""Skrip deployment staging: guard prasyarat dan jalur seed end-to-end (SQLite uji)."""

from __future__ import annotations

import importlib.util
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, insert, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from api.database import SQLITE_SCHEMA_TRANSLATE_MAP, Base
from api.models import (
    AuditEvent,
    Customer,
    GoldenCustomer,
    ModelPredictionRun,
    Role,
    SourceIdentityMapping,
    User,
)
from services.data.ingestion.source_tables import SOURCE_TABLES

ROOT = Path(__file__).resolve().parents[2]
NOW = datetime(2026, 12, 6, tzinfo=timezone.utc)
PASSWORDS = {
    "DEMO100_ADMIN_PASSWORD": "Staging-Admin-Demo-2026",
    "DEMO100_ANALYST_PASSWORD": "Staging-Analyst-Demo-2026",
    "DEMO100_OPERATOR_PASSWORD": "Staging-Operator-Demo-2026",
    "DEMO100_CAMPAIGN_PASSWORD": "Staging-Campaign-Demo-2026",
}
PG_ENV = {
    "DATABASE_URL": "postgresql+psycopg://deploy:secret@db.staging.example:5432/vteki",
    "VTEKI_ALLOW_SYNTHETIC_DEMO": "true",
    **PASSWORDS,
}


def _load(name: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


deploy = _load("deploy_staging_seed")


@pytest.fixture
def db():
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    ).execution_options(schema_translate_map=SQLITE_SCHEMA_TRANSLATE_MAP)
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine, expire_on_commit=False)()
    try:
        yield session
    finally:
        session.close()
        engine.dispose()


# ---------------------------------------------------------------- guards


def test_guard_refuses_production_even_with_gate():
    env = {**PG_ENV, "APP_ENV": "production"}
    with pytest.raises(deploy.DeployRefused, match="produksi"):
        deploy.check_target_guards(env)


def test_guard_refuses_without_synthetic_gate():
    env = {**PG_ENV, "VTEKI_ALLOW_SYNTHETIC_DEMO": "false"}
    with pytest.raises(deploy.DeployRefused, match="VTEKI_ALLOW_SYNTHETIC_DEMO"):
        deploy.check_target_guards(env)


def test_guard_refuses_non_postgres_and_hides_credentials():
    env = {**PG_ENV, "DATABASE_URL": "sqlite:///tmp.db"}
    with pytest.raises(deploy.DeployRefused, match="PostgreSQL"):
        deploy.check_target_guards(env)
    target = deploy.check_target_guards(PG_ENV)
    assert "secret" not in target and "deploy" not in target
    assert target == "db.staging.example:5432/vteki"


def test_guard_refuses_placeholder_or_short_passwords():
    env = {
        **PG_ENV,
        "DEMO100_ADMIN_PASSWORD": "short",
        "DEMO100_ANALYST_PASSWORD": "replace-with-a-unique-password",
    }
    with pytest.raises(deploy.DeployRefused) as info:
        deploy.check_passwords(env)
    message = str(info.value)
    assert "DEMO100_ADMIN_PASSWORD" in message and "placeholder" in message


# ---------------------------------------------------------------- end-to-end


def _roles(db):
    db.add_all(
        [Role(name=n) for n in ("admin", "analyst", "operator", "campaign_manager")]
    )
    db.flush()


def _insert_source(db, table: str, values: dict) -> None:
    t = SOURCE_TABLES[table]
    row = {"source_batch_id": "deploy-batch", **values}
    if "created_at" in t.c.keys():
        row.setdefault("created_at", NOW)
    for column in t.columns:
        if column.name in row or column.nullable or column.server_default is not None:
            continue
        kind = type(column.type).__name__
        row[column.name] = {"Boolean": True, "Date": date(2026, 1, 1)}.get(
            kind, 0 if kind in ("Integer", "BigInteger", "SmallInteger") else "x"
        )
        if kind == "DateTime":
            row[column.name] = NOW
    db.execute(insert(t), [row])


def _connected_customer(db) -> str:
    golden = str(uuid4())
    db.add(
        GoldenCustomer(
            golden_customer_id=golden,
            first_source_batch_id="b",
            anchor_source_id="SRC-1",
            status="APPROVED",
        )
    )
    db.flush()
    db.execute(
        insert(SourceIdentityMapping),
        [
            {
                "source_customer_id": "SRC-1",
                "golden_customer_id": golden,
                "registry_version": "r",
                "source_batch_id": "deploy-batch",
                "assignment_type": "EXACT",
                "assigned_at": NOW,
            }
        ],
    )
    db.add(
        Customer(
            customer_code="SRC-1",
            full_name="Pelanggan Demo",
            email="src1@example.com",
            segment="DEMO100",
            is_demo=False,
            golden_customer_id=golden,
        )
    )
    _insert_source(
        db,
        "crm_customers",
        {
            "crm_customer_id": "SRC-1",
            "full_name": "Budi Demo",
            "join_date": (NOW - timedelta(days=400)).date(),
            "preferred_branch_code": "BR",
            "status": "ACTIVE",
            "source_updated_at": NOW,
            "birth_month": 3,
            "gender": "M",
            "city": "X",
        },
    )
    _insert_source(
        db,
        "membership_events",
        {
            "event_id": "M1",
            "source_customer_ref": "SRC-1",
            "member_code": "MB",
            "event_type": "RENEWAL",
            "occurred_at": NOW,
            "period_start": NOW,
            "expires_at": NOW + timedelta(days=20),
            "membership_tier": "GOLD",
        },
    )
    for channel, cid in (("EMAIL", "C-EM"), ("PUSH", "C-PU")):
        _insert_source(
            db,
            "consent_events",
            {
                "source_consent_id": cid,
                "source_customer_ref": "SRC-1",
                "purpose": "MARKETING",
                "channel_code": channel,
                "state": "OPT_IN",
                "captured_at": NOW - timedelta(days=30),
                "expires_at": NOW + timedelta(days=365),
                "capture_source": "CRM",
            },
        )
    db.flush()
    return golden


def test_deploy_seed_end_to_end_reaches_score_ready(db, monkeypatch):
    for key, value in {
        **PG_ENV,
        "DEMO100_ADMIN_PASSWORD": PASSWORDS["DEMO100_ADMIN_PASSWORD"],
    }.items():
        monkeypatch.setenv(key, value)
    monkeypatch.setenv("VTEKI_ALLOW_SYNTHETIC_DEMO", "true")
    monkeypatch.delenv("APP_ENV", raising=False)
    _roles(db)
    _connected_customer(db)

    summary = deploy.deploy_seed(
        db, dict(PG_ENV), model_limit=1, now=NOW + timedelta(days=5)
    )

    assert [a["status"] for a in summary["accounts"]] == ["created"] * 4
    emails = {u.email for u in db.scalars(select(User)).all()}
    assert {
        "admin.demo100@example.com",
        "analyst.demo100@example.com",
        "operator.demo100@example.com",
        "campaign.demo100@example.com",
    } <= emails
    run = db.get(ModelPredictionRun, summary["model"]["run_id"])
    assert run.usage_approved is True and run.reviewed_by != run.submitted_by
    assert summary["score_ready_count"] >= 1
    decision = summary["nba_decisions"][0]
    assert decision["score_state"] == "SCORE_READY"
    assert decision["serving_ready"] is True
    assert decision["expected_value_present"] is True
    assert decision["is_simulated"] is True


def test_deploy_seed_is_partial_without_mapped_customers(db, monkeypatch):
    for key, value in PG_ENV.items():
        monkeypatch.setenv(key, value)
    _roles(db)
    golden = str(uuid4())
    db.add(
        GoldenCustomer(
            golden_customer_id=golden,
            first_source_batch_id="b",
            anchor_source_id="X",
            status="APPROVED",
        )
    )
    db.flush()
    db.execute(
        insert(SourceIdentityMapping),
        [
            {
                "source_customer_id": "NOT-REGISTERED",
                "golden_customer_id": golden,
                "registry_version": "r",
                "source_batch_id": "deploy-batch",
                "assignment_type": "EXACT",
                "assigned_at": NOW,
            }
        ],
    )
    db.flush()
    with pytest.raises(deploy.DeployPartial):
        deploy.deploy_seed(db, dict(PG_ENV), model_limit=1, now=NOW + timedelta(days=5))


# ---------------------------------------------------------------- Opsi A (B2)


seed_module = _load("seed_demo_approved_model")


def _admin(db):
    return db.scalar(select(User).where(User.email == "admin.demo100@example.com"))


def test_deploy_seed_promotes_provisional_demo_golden_and_reaches_score_ready(
    db, monkeypatch
):
    for key, value in PG_ENV.items():
        monkeypatch.setenv(key, value)
    monkeypatch.delenv("APP_ENV", raising=False)
    _roles(db)
    golden = _connected_customer(db)
    db.get(GoldenCustomer, golden).status = "PROVISIONAL"
    db.flush()

    summary = deploy.deploy_seed(
        db, dict(PG_ENV), model_limit=1, now=NOW + timedelta(days=5)
    )

    assert db.get(GoldenCustomer, golden).status == "APPROVED"
    assert summary["model"]["golden_identities_approved"] == [golden]
    assert summary["score_ready_count"] >= 1
    assert summary["nba_decisions"][0]["score_state"] == "SCORE_READY"
    audit = db.scalars(
        select(AuditEvent).where(
            AuditEvent.event_type == "identity.demo_golden_approved"
        )
    ).all()
    assert len(audit) == 1
    assert audit[0].details["cr_reference"] == "CR-DEMO-01"
    assert audit[0].details["previous_status"] == "PROVISIONAL"


@pytest.mark.parametrize("other_status", ["REVIEW_REQUIRED", "REJECTED"])
def test_promotion_never_touches_review_required_or_rejected(db, other_status):
    _roles(db)
    golden = _connected_customer(db)
    db.get(GoldenCustomer, golden).status = other_status
    db.flush()

    promoted = seed_module.approve_demo_golden_identities(
        db,
        admin=_admin(db) or db.scalar(select(User)),
        env=dict(PG_ENV),
        when=NOW,
        correlation_id="t",
    )

    assert promoted == []
    assert db.get(GoldenCustomer, golden).status == other_status


def test_promotion_refused_when_synthetic_gate_closed(db):
    _roles(db)
    golden = _connected_customer(db)
    db.get(GoldenCustomer, golden).status = "PROVISIONAL"
    db.flush()
    env = {**PG_ENV, "VTEKI_ALLOW_SYNTHETIC_DEMO": "false"}

    with pytest.raises(seed_module.SeedRefused, match="gerbang"):
        seed_module.approve_demo_golden_identities(
            db,
            admin=db.scalar(select(User)) or _admin(db),
            env=env,
            when=NOW,
            correlation_id="t",
        )
    assert db.get(GoldenCustomer, golden).status == "PROVISIONAL"
