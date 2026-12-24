"""DB-backed development scoring stays pending review; SQLite only."""

import copy
import csv
import hashlib
import json
import os
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path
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
    SourceIdentityMapping,
    User,
)
from api.security import create_access_token
from services.data.ingestion.contracts import SCHEMA_VERSION, TABLES
from services.data.ingestion.pg_loader import PostgresIngestionLoader
from services.data.ingestion.source_tables import SOURCE_TABLES

PATH = "/dev/scores/runs"
CUTOFF = datetime.fromisoformat("2026-12-05T23:59:59+07:00").astimezone(timezone.utc)
# Same manifest shape as scripts/prepare_synthetic_demo_package.py.
MANIFEST = {
    "schema_version": SCHEMA_VERSION,
    "as_of_date": CUTOFF.date().isoformat(),
    "seed": 42,
    "observation_period": {
        "from": "2025-12-01T00:00:00+07:00",
        "to": "2026-12-05T23:59:59+07:00",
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
    with factory.begin() as db:
        db.add(
            SourceIdentityMapping(
                source_customer_id="source-1",
                golden_customer_id=str(UUID(int=1)),
                registry_version="v1",
                source_batch_id=BODY["source_batch_id"],
                assignment_type="NEW",
            )
        )
        db.execute(
            SOURCE_TABLES["transactions"].insert(),
            [
                {
                    "source_transaction_id": "tx-1",
                    "source_customer_ref": "source-1",
                    "source_system": "POS",
                    "branch_code": None,
                    "channel_code": "POS",
                    "transaction_datetime": CUTOFF,
                    "gross_amount": 400000,
                    "net_amount": 400000,
                    "actual_revenue": 400000,
                    "status": "COMPLETED",
                    "source_batch_id": BODY["source_batch_id"],
                    "created_at": CUTOFF,
                }
            ],
        )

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
    assert run["manifest"]["clv_fields_produced"] is True
    assert run["manifest"]["clv_retention_table"]["version"] == (
        "clv-retention-lifecycle-12m-empirical-dev-1"
    )
    assert run["manifest"]["is_simulated"] is True
    assert client.post(PATH, json=BODY, headers=tokens["admin"]).status_code == 409
    # Same instant, different offset must remain same input.
    assert (
        client.post(
            PATH,
            json={**BODY, "cutoff_at": "2026-12-05T23:59:59+07:00"},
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
        # One mapped transaction: observed value only, FRD INSUFFICIENT_HISTORY.
        assert row["clv_amount"] == 400000
        assert row["clv_tier"] == "INSUFFICIENT_HISTORY"
        assert row["clv_status"] == "INSUFFICIENT_HISTORY"
        assert "CLV_UNAVAILABLE" not in row["contract_status_reasons"]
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


def test_source_mapping_missing_or_wrong_registry_fails_closed(env):
    client, factory, tokens, _ = env
    with factory.begin() as db:
        db.query(SourceIdentityMapping).one().registry_version = "different"
    assert client.post(PATH, json=BODY, headers=tokens["admin"]).status_code == 409
    with factory.begin() as db:
        db.query(SourceIdentityMapping).delete()
    assert client.post(PATH, json=BODY, headers=tokens["admin"]).status_code == 409
    with factory() as db:
        assert db.query(ModelPredictionRun).count() == 0


def test_real_revenue_window_dedup_and_unavailable_factor(env):
    from api.dev_scores import _clv_revenues
    from scripts.score_generator_refresh import clv_for_customer, to_ai_scores
    from services.data.models.score_contract import validate_score_handoff

    client, factory, tokens, _ = env
    tx = SOURCE_TABLES["transactions"]
    with factory.begin() as db:
        original = dict(db.execute(tx.select()).mappings().one())
        # SQLite stores source wall time; cutoff is UTC, source is +07:00.
        local_cutoff = CUTOFF.astimezone(timezone(timedelta(hours=7)))
        changes = [
            {"source_transaction_id": "duplicate"},
            {
                "source_transaction_id": "eligible",
                "actual_revenue": 200000,
                "net_amount": 200000,
                "gross_amount": 250000,
                "status": "PARTIAL_REFUND",
                "transaction_datetime": local_cutoff,
            },
            {
                "source_transaction_id": "old",
                "transaction_datetime": local_cutoff - timedelta(days=365),
            },
            {
                "source_transaction_id": "future",
                "transaction_datetime": local_cutoff + timedelta(seconds=1),
            },
            {"source_transaction_id": "cancelled", "status": "CANCELLED"},
            {"source_transaction_id": "unmapped", "source_customer_ref": "other"},
            {"source_transaction_id": "other-batch", "source_batch_id": "b" * 64},
        ]
        db.execute(tx.insert(), [original | change for change in changes])
        snapshots = db.query(RFMLifecycleSnapshot).all()
        revenues = _clv_revenues(db, snapshots, local_cutoff)
        assert revenues == {str(UUID(int=1)): [200000, 400000]}
    response = client.post(PATH, json=BODY, headers=tokens["analyst"])
    assert response.status_code == 201, response.text
    with factory() as db:
        row = db.query(ModelPredictionRecord).one().source_record
        expected = clv_for_customer(
            row["customer_id"],
            [200000, 400000],
            "ACTIVE",
            factors={"ACTIVE": 1507 / 1510},
            retention_version="clv-retention-lifecycle-12m-empirical-dev-1",
            computed_at=datetime.now(timezone.utc),
        )
        assert {k: row[k] for k in expected} == expected
        check = validate_score_handoff(
            to_ai_scores(row),
            expected_customer_id=row["customer_id"],
            known_at=CUTOFF + timedelta(days=1),
        )
        assert check.valid, check.errors
    with factory.begin() as db:
        db.query(RFMLifecycleSnapshot).one().lifecycle = "DORMANT"
    response = client.post(PATH, json=BODY, headers=tokens["analyst"])
    assert response.status_code == 201, response.text
    with factory() as db:
        row = (
            db.query(ModelPredictionRecord)
            .order_by(ModelPredictionRecord.id.desc())
            .first()
            .source_record
        )
        assert row["clv_amount"] is row["clv_tier"] is None
        assert row["clv_status"] == "FORWARD_UNAVAILABLE"
        assert "CLV_UNAVAILABLE" in row["contract_status_reasons"]
        check = validate_score_handoff(
            to_ai_scores(row),
            expected_customer_id=row["customer_id"],
            known_at=CUTOFF + timedelta(days=1),
        )
        assert set(check.errors) == {"clv_amount_invalid", "clv_tier_unknown"}


def test_changed_source_revenue_invalidates_idempotency(env):
    client, factory, tokens, _ = env
    assert client.post(PATH, json=BODY, headers=tokens["admin"]).status_code == 201
    with factory.begin() as db:
        db.execute(SOURCE_TABLES["transactions"].update().values(actual_revenue=450000))
    assert client.post(PATH, json=BODY, headers=tokens["admin"]).status_code == 201
    with factory() as db:
        assert db.query(ModelPredictionRun).count() == 2


def test_cutoff_before_retention_outcome_end_is_rejected(env):
    from api.dev_scores import _review_records

    client, factory, tokens, _ = env
    # Retention outcomes end 2026-12-05T23:59:59+07:00; one second earlier leaks.
    early = CUTOFF - timedelta(seconds=1)
    with factory.begin() as db:
        snapshot = db.query(RFMLifecycleSnapshot).one()
        with pytest.raises(ValueError, match="retention outcome"):
            _review_records(
                [snapshot], early.isoformat(), {snapshot.golden_customer_id: []}
            )
        snapshot.cutoff_at = early
    response = client.post(
        PATH, json={**BODY, "cutoff_at": early.isoformat()}, headers=tokens["admin"]
    )
    assert response.status_code == 409, response.text
    with factory() as db:
        assert db.query(ModelPredictionRun).count() == 0


def test_retention_asset_failure_is_503(env, monkeypatch, tmp_path):
    from api import dev_scores

    client, _, tokens, _ = env
    dev_scores._retention.cache_clear()
    # Keep model cache loaded, then test only the independently pinned CLV asset.
    dev_scores._models()
    monkeypatch.setattr(dev_scores, "ASSETS", tmp_path)
    try:
        assert client.post(PATH, json=BODY, headers=tokens["admin"]).status_code == 503
    finally:
        dev_scores._retention.cache_clear()


def test_offline_100_customer_clv_parity(env):
    """Local private inputs never copied into the repo; CI has synthetic tests above."""
    from scripts.score_generator_refresh import to_ai_scores
    from services.data.ingestion.pg_loader import _typed_value
    from services.data.models.score_contract import validate_score_handoff

    root = Path(
        "D:/Projects/vteki-customer-intelligence/temp/opencode/generator-refresh-20261205"
    )
    required = [
        "predictions/records.jsonl",
        "package/generation_manifest.json",
        "package/transactions.csv",
        "segments.csv",
        "resolution/mapping.csv",
    ]
    if not all((root / name).is_file() for name in required):
        pytest.skip("Local generator-refresh artifacts absent")

    def csv_rows(name):
        with (root / name).open(encoding="utf-8", newline="") as stream:
            return list(csv.DictReader(stream))

    expected = [
        json.loads(line)
        for line in (root / required[0]).read_text("utf-8").splitlines()
    ]
    manifest = json.loads((root / required[1]).read_text("utf-8"))
    batch_id = PostgresIngestionLoader.compute_batch_id(manifest)
    client, factory, tokens, _ = env
    with factory.begin() as db:
        db.query(RFMLifecycleSnapshot).delete()
        db.query(SourceIdentityMapping).delete()
        db.execute(SOURCE_TABLES["transactions"].delete())
        db.add(
            IngestionBatch(
                batch_id=batch_id,
                schema_version=SCHEMA_VERSION,
                seed=manifest["seed"],
                as_of_date=datetime.fromisoformat(manifest["as_of_date"]).date(),
                manifest_payload=manifest,
                table_checksums=manifest["tables"],
                row_counts={k: v["row_count"] for k, v in manifest["tables"].items()},
                status="PUBLISHED",
                published_at=CUTOFF,
            )
        )
        for r in csv_rows("resolution/mapping.csv"):
            db.add(
                GoldenCustomer(
                    golden_customer_id=r["golden_customer_id"],
                    first_source_batch_id=batch_id,
                    anchor_source_id=r["source_customer_id"],
                )
            )
            db.add(
                SourceIdentityMapping(
                    source_customer_id=r["source_customer_id"],
                    golden_customer_id=r["golden_customer_id"],
                    registry_version="v1",
                    source_batch_id=batch_id,
                    assignment_type="NEW",
                )
            )
        for r in csv_rows("segments.csv"):
            values = {
                k: (int(v) if v else None)
                for k, v in r.items()
                if k
                not in {
                    "golden_customer_id",
                    "cutoff_at",
                    "identity_status",
                    "lifecycle",
                    "rule_version",
                    "rfm_code",
                }
            }
            db.add(
                RFMLifecycleSnapshot(
                    **values,
                    golden_customer_id=r["golden_customer_id"],
                    cutoff_at=datetime.fromisoformat(r["cutoff_at"]).astimezone(
                        timezone.utc
                    ),
                    identity_status=r["identity_status"],
                    lifecycle=r["lifecycle"],
                    rule_version=r["rule_version"],
                    rfm_code=r["rfm_code"],
                    identity_registry_version="v1",
                    source_batch_id=batch_id,
                )
            )
        tx = SOURCE_TABLES["transactions"]
        db.execute(
            tx.insert(),
            [
                {
                    **{
                        c.name: _typed_value(r[c.name], c, "transactions")
                        for c in tx.columns
                        if c.name in r
                    },
                    "source_batch_id": batch_id,
                    "created_at": CUTOFF,
                }
                for r in csv_rows("package/transactions.csv")
            ],
        )
    response = client.post(
        PATH,
        json={
            "source_batch_id": batch_id,
            "cutoff_at": expected[0]["cutoff_at"],
        },
        headers=tokens["analyst"],
    )
    assert response.status_code == 201, response.text
    assert response.json()["usage_approved"] is None
    assert response.json()["review_status"] == "pending_review"
    with factory() as db:
        actual = {
            r.customer_id: r.source_record for r in db.query(ModelPredictionRecord)
        }
    assert len(actual) == len(expected) == 100
    checks = []
    for row in expected:
        got = actual[row["customer_id"]]
        assert {k: got[k] for k in row if k.startswith("clv_")} == {
            k: v for k, v in row.items() if k.startswith("clv_")
        }
        checks.append(
            validate_score_handoff(
                to_ai_scores(got),
                expected_customer_id=got["customer_id"],
                known_at=datetime.fromisoformat("2026-12-10T23:59:59+07:00"),
            )
        )
    assert Counter(r["contract_status"] for r in actual.values()) == {
        "SCHEMA_PARTIAL": 100
    }
    assert sum(check.valid for check in checks) == 99
    assert Counter(error for check in checks for error in check.errors) == {
        "clv_amount_invalid": 1,
        "clv_tier_unknown": 1,
    }


def test_request_schema_constrains_inputs(env):
    client, _, tokens, _ = env
    for change in ({"source_batch_id": "bad"}, {"cutoff_at": "2026-12-01T00:00:00"}):
        assert (
            client.post(
                PATH, json={**BODY, **change}, headers=tokens["admin"]
            ).status_code
            == 422
        )
