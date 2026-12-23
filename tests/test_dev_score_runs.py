"""DB-backed development scoring stays pending review; SQLite only."""

import copy
import hashlib
import os
from datetime import datetime, timezone
from uuid import UUID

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
    IngestionBatch,
    ModelPredictionRecord,
    ModelPredictionRun,
    RegistryVersion,
    RFMLifecycleSnapshot,
    Role,
    User,
)
from api.security import create_access_token
from services.data.ingestion.contracts import SCHEMA_VERSION, TABLES
from services.data.ingestion.pg_loader import PostgresIngestionLoader

PATH = "/dev/scores/runs"
CUTOFF = datetime(2026, 12, 1, tzinfo=timezone.utc)
# Same manifest shape as scripts/prepare_synthetic_demo_package.py.
MANIFEST = {
    "schema_version": SCHEMA_VERSION,
    "as_of_date": CUTOFF.date().isoformat(),
    "seed": 42,
    "observation_period": {
        "from": "2025-12-01T00:00:00+07:00",
        "to": "2026-12-01T23:59:59+07:00",
    },
    "timezone": "Asia/Jakarta",
    "generator": "vteki-offline-source-subset",
    "tables": {
        name: {
            "row_count": 1,
            "schema_version": SCHEMA_VERSION,
            "sha256": hashlib.sha256(name.encode()).hexdigest(),
        }
        for name in TABLES
    },
    "provenance": {
        "source_manifest_sha256": "c" * 64,
        "selection": "first CRM rows in source file order",
        "source_crm_rows": 1,
        "identity_approval": "NOT_ESTABLISHED",
    },
}
MANIFEST["volumes"] = {
    name.removesuffix(".csv"): meta["row_count"]
    for name, meta in MANIFEST["tables"].items()
}
MANIFEST["checksums_sha256"] = {
    name: meta["sha256"] for name, meta in MANIFEST["tables"].items()
}
BODY = {
    "source_batch_id": PostgresIngestionLoader.compute_batch_id(MANIFEST),
    "cutoff_at": CUTOFF.isoformat(),
}


@pytest.fixture
def env(monkeypatch):
    import secrets

    monkeypatch.setenv("VTEKI_DEMO_SYNTHETIC_FEED", "true")
    monkeypatch.delenv("APP_ENV", raising=False)
    monkeypatch.delenv("VERCEL_ENV", raising=False)
    key = secrets.token_hex(32)
    monkeypatch.setattr("api.security._get_jwt_secret", lambda: key)
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    ).execution_options(schema_translate_map=SQLITE_SCHEMA_TRANSLATE_MAP)
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    tokens = {}
    with factory.begin() as db:
        for name in ("admin", "analyst", "marketer"):
            user = User(
                email=f"{name}@example.com",
                password_hash="unused",
                roles=[Role(name=name)],
            )
            db.add(user)
            db.flush()
            tokens[name] = {"Authorization": f"Bearer {create_access_token(user)}"}
        db.add(RegistryVersion(version_tag="v1", algorithm="exact"))
        db.add(
            IngestionBatch(
                batch_id=BODY["source_batch_id"],
                as_of_date=CUTOFF.date(),
                schema_version=SCHEMA_VERSION,
                seed=MANIFEST["seed"],
                manifest_payload=copy.deepcopy(MANIFEST),
                table_checksums=copy.deepcopy(MANIFEST["tables"]),
                row_counts={
                    name: meta["row_count"] for name, meta in MANIFEST["tables"].items()
                },
                status="PUBLISHED",
                published_at=CUTOFF,
            )
        )

    def add_snapshot(index=1, **extra):
        with factory.begin() as db:
            golden = str(UUID(int=index))
            if db.get(GoldenCustomer, golden) is None:
                db.add(
                    GoldenCustomer(
                        golden_customer_id=golden,
                        first_source_batch_id=BODY["source_batch_id"],
                        anchor_source_id=str(index),
                    )
                )
                db.flush()
            db.add(
                RFMLifecycleSnapshot(
                    golden_customer_id=golden,
                    cutoff_at=CUTOFF,
                    identity_registry_version="v1",
                    rule_version="v1",
                    source_batch_id=BODY["source_batch_id"],
                    identity_status="PROVISIONAL",
                    recency_days=20,
                    frequency=5,
                    monetary=800000,
                    rfm_window_days=365,
                    r_score=3,
                    f_score=3,
                    m_score=3,
                    rfm_code="333",
                    tenure_days=300,
                    transactions_60d=2,
                    transactions_90d=3,
                    revenue_90d=400000,
                    lifecycle="ACTIVE",
                    **extra,
                )
            )

    add_snapshot()

    def override_db():
        with factory() as db:
            yield db

    previous_audit = getattr(app.state, "audit_session_factory", None)
    app.dependency_overrides[get_db] = override_db
    app.state.audit_session_factory = factory
    try:
        with TestClient(app) as client:
            yield client, factory, tokens, add_snapshot
    finally:
        app.dependency_overrides.pop(get_db, None)
        app.state.audit_session_factory = previous_audit
        engine.dispose()


def test_pending_run_repeat_conflict_and_truthful_records(env):
    client, factory, tokens, _ = env
    before = datetime.now(timezone.utc)
    response = client.post(PATH, json=BODY, headers=tokens["analyst"])
    assert response.status_code == 201, response.text
    run = response.json()
    assert run["review_status"] == "pending_review"
    assert run["record_count"] == 1
    assert run["usage_approved"] is None
    assert run["serving_ready"] is False
    assert run["manifest"]["development_only"] is True
    assert run["manifest"]["approved"] is False
    assert run["manifest"]["clv_fields_produced"] is False
    assert run["manifest"]["is_simulated"] is True
    assert client.post(PATH, json=BODY, headers=tokens["admin"]).status_code == 409
    # Same instant, different offset must remain same input.
    assert (
        client.post(
            PATH,
            json={**BODY, "cutoff_at": "2026-12-01T07:00:00+07:00"},
            headers=tokens["admin"],
        ).status_code
        == 409
    )
    with factory() as db:
        assert db.query(ModelPredictionRun).count() == 1
        row = db.query(ModelPredictionRecord).one().source_record
        assert row["contract_status"] == "SCHEMA_PARTIAL"
        assert row["reason_codes"]
        assert row["development_only"] is True
        assert row["is_simulated"] is True
        assert row["approved"] is row["serving_ready"] is False
        assert row["identity_status"] == "PROVISIONAL"
        assert row["lifecycle_stage"] == "ACTIVE"
        assert "clv_amount" not in row
        assert 0 <= row["propensity_purchase"] <= 1
        assert 0 <= row["propensity_renew"] <= 1
        assert (
            before
            <= datetime.fromisoformat(row["score_generated_at"])
            <= datetime.now(timezone.utc)
        )


def test_synthetic_gate_closed_creates_no_run(env, monkeypatch):
    client, factory, tokens, _ = env
    monkeypatch.setenv("VTEKI_DEMO_SYNTHETIC_FEED", "false")
    monkeypatch.setenv("VTEKI_ALLOW_SYNTHETIC_DEMO", "false")
    assert client.post(PATH, json=BODY, headers=tokens["admin"]).status_code == 403
    with factory() as db:
        assert db.query(ModelPredictionRun).count() == 0
        assert db.query(ModelPredictionRecord).count() == 0


def test_generator_synthetic_manifest_also_accepted(env):
    client, factory, tokens, _ = env
    # generator/generate.py batches stay scoreable alongside the demo subset.
    with factory.begin() as db:
        batch = db.get(IngestionBatch, BODY["source_batch_id"])
        batch.manifest_payload = {**MANIFEST, "generator": "vteki-synthetic-data"}
    assert client.post(PATH, json=BODY, headers=tokens["admin"]).status_code == 201


def _tampered_tables():
    tables = copy.deepcopy(MANIFEST["tables"])
    tables["transactions.csv"]["sha256"] = "0" * 64
    return tables


@pytest.mark.parametrize(
    "change",
    [
        {"manifest_payload": {**MANIFEST, "generator": "real-data"}},
        {"manifest_payload": {}},
        {"manifest_payload": None},
        {"manifest_payload": []},
        {"status": "STAGED"},
        {"status": "REJECTED"},
        {"published_at": None},
        # Stored checksums disagree with manifest.
        {"table_checksums": _tampered_tables()},
        # Manifest and checksums agree but no longer hash to the batch ID.
        {
            "manifest_payload": {**MANIFEST, "tables": _tampered_tables()},
            "table_checksums": _tampered_tables(),
        },
        {"row_counts": {"transactions.csv": 2}},
        {"manifest_payload": {**MANIFEST, "as_of_date": "2026-11-30"}},
    ],
)
def test_untrusted_batch_creates_no_run(env, change):
    client, factory, tokens, _ = env
    with factory.begin() as db:
        batch = db.get(IngestionBatch, BODY["source_batch_id"])
        for key, value in change.items():
            setattr(batch, key, value)
    response = client.post(PATH, json=BODY, headers=tokens["admin"])
    assert response.status_code == 409, response.text
    assert response.json()["detail"] == (
        "Source batch provenance is incomplete or inconsistent"
    )
    with factory() as db:
        assert db.query(ModelPredictionRun).count() == 0
        assert db.query(ModelPredictionRecord).count() == 0


def test_missing_batch_with_snapshots_creates_no_run(env):
    client, factory, tokens, _ = env
    with factory.begin() as db:
        db.delete(db.get(IngestionBatch, BODY["source_batch_id"]))
    assert client.post(PATH, json=BODY, headers=tokens["admin"]).status_code == 404
    with factory() as db:
        assert db.query(ModelPredictionRun).count() == 0
        assert db.query(ModelPredictionRecord).count() == 0


def test_changed_features_create_new_run(env):
    client, factory, tokens, _ = env
    assert client.post(PATH, json=BODY, headers=tokens["admin"]).status_code == 201
    with factory.begin() as db:
        db.query(RFMLifecycleSnapshot).one().monetary += 1
    assert client.post(PATH, json=BODY, headers=tokens["admin"]).status_code == 201
    with factory() as db:
        assert db.query(ModelPredictionRun).count() == 2


def test_duplicate_customer_versions_conflict(env):
    client, factory, tokens, _ = env
    with factory.begin() as db:
        original = db.query(RFMLifecycleSnapshot).one()
        values = {
            column.name: getattr(original, column.name)
            for column in RFMLifecycleSnapshot.__table__.columns
            if column.name != "id"
        }
        values["rule_version"] = "v2"
        db.add(RFMLifecycleSnapshot(**values))
    assert client.post(PATH, json=BODY, headers=tokens["admin"]).status_code == 409
    with factory() as db:
        assert db.query(ModelPredictionRun).count() == 0


def test_auth_and_missing_batch(env):
    client, _, tokens, _ = env
    assert client.post(PATH, json=BODY).status_code == 401
    assert client.post(PATH, json=BODY, headers=tokens["marketer"]).status_code == 403
    assert (
        client.post(
            PATH, json={**BODY, "source_batch_id": "b" * 64}, headers=tokens["admin"]
        ).status_code
        == 404
    )


def test_limit_and_invalid_snapshot_are_business_conflicts(env):
    client, factory, tokens, add = env
    with factory.begin() as db:
        db.query(RFMLifecycleSnapshot).one().rfm_window_days = 90
    assert client.post(PATH, json=BODY, headers=tokens["admin"]).status_code == 409
    with factory.begin() as db:
        db.query(RFMLifecycleSnapshot).one().rfm_window_days = 365
    for i in range(2, 102):
        add(i)
    assert client.post(PATH, json=BODY, headers=tokens["admin"]).status_code == 409
    with factory() as db:
        assert db.query(ModelPredictionRun).count() == 0


def test_request_schema_constrains_inputs(env):
    client, _, tokens, _ = env
    for change in ({"source_batch_id": "bad"}, {"cutoff_at": "2026-12-01T00:00:00"}):
        assert (
            client.post(
                PATH, json={**BODY, **change}, headers=tokens["admin"]
            ).status_code
            == 422
        )
