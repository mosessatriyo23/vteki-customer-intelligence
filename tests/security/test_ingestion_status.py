"""Status ingest per batch (Item #6, FRD FR-CDI-001): RBAC, konsistensi, dan kejujuran.

Payload mentah yang memuat penanda PII tidak boleh pernah muncul di respons.
"""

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
from api.models import IngestionBatch, IngestionRawRow, Role, User
from api.security import hash_password

ROLES = ("admin", "analyst", "campaign_manager", "operator")
PII_MARKER = "NAMA-PII-JANGAN-BOCOR"
GOOD = "a" * 64
BAD = "b" * 64
NOW = datetime(2026, 12, 5, 8, 0, tzinfo=timezone.utc)
MANIFEST = {
    "generator": "vteki-synthetic-data",
    "seed": 20260906,
    "as_of_date": "2026-12-05",
    "observation_period": {
        "from": "2025-06-01T00:00:00+07:00",
        "to": "2026-12-05T00:00:00+07:00",
    },
}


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


def _batch(
    factory,
    batch_id,
    *,
    status="PUBLISHED",
    counts=None,
    manifest_rows=None,
    reasons=None,
):
    counts = counts if counts is not None else {"crm_customers.csv": 3}
    manifest_rows = (
        manifest_rows if manifest_rows is not None else {"crm_customers.csv": 3}
    )
    with factory.begin() as db:
        db.add(
            IngestionBatch(
                batch_id=batch_id,
                schema_version="2.0.0",
                seed=20260906,
                as_of_date=NOW.date(),
                manifest_payload=MANIFEST,
                table_checksums={
                    name: {"row_count": rows, "sha256": GOOD}
                    for name, rows in manifest_rows.items()
                },
                status=status,
                rejection_reasons=reasons,
                row_counts=counts,
                loaded_at=NOW,
                published_at=NOW if status == "PUBLISHED" else None,
            )
        )
        for index in range(sum(counts.values())):
            db.add(
                IngestionRawRow(
                    batch_id=batch_id,
                    table_name="crm_customers.csv",
                    source_id=f"src-{index}",
                    payload={"full_name": PII_MARKER},
                )
            )


def test_requires_authentication(ctx):
    client, _, _ = ctx
    assert client.get("/ingestion/batches").status_code == 401


def test_operator_and_campaign_manager_are_forbidden(ctx):
    client, factory, headers = ctx
    _batch(factory, GOOD)
    for role in ("operator", "campaign_manager"):
        assert (
            client.get("/ingestion/batches", headers=headers[role]).status_code == 403
        )


def test_empty_state_is_honest_and_not_filled(ctx):
    client, _, headers = ctx
    body = client.get("/ingestion/batches", headers=headers["analyst"]).json()
    assert body["empty"] is True
    assert body["batches"] == []
    assert "tidak mengarang" in body["empty_message"]


def test_published_batch_is_consistent_and_never_leaks_payload(ctx):
    client, factory, headers = ctx
    _batch(factory, GOOD)
    listing = client.get("/ingestion/batches", headers=headers["admin"]).json()
    assert listing["empty"] is False
    assert listing["batches"][0]["loaded_rows_total"] == 3

    detail = client.get(f"/ingestion/batches/{GOOD}", headers=headers["analyst"])
    assert detail.status_code == 200
    body = detail.json()
    assert body["row_counts_consistent_with_manifest"] is True
    assert body["validation_state"] == "VALIDATED_AND_LOADED"
    row = body["tables"][0]
    assert row["expected_rows"] == row["loaded_rows"] == row["staged_raw_rows"] == 3
    assert body["manifest"]["seed"] == 20260906
    assert PII_MARKER not in detail.text


def test_count_mismatch_needs_review(ctx):
    client, factory, headers = ctx
    _batch(
        factory,
        GOOD,
        counts={"crm_customers.csv": 2},
        manifest_rows={"crm_customers.csv": 3},
    )
    body = client.get(f"/ingestion/batches/{GOOD}", headers=headers["admin"]).json()
    assert body["row_counts_consistent_with_manifest"] is False
    assert body["validation_state"] == "NEEDS_REVIEW"


def test_rejected_batch_shows_reasons_not_invented_counts(ctx):
    client, factory, headers = ctx
    reasons = {"QUARANTINE_SCHEMA": 30}
    _batch(
        factory,
        BAD,
        status="REJECTED",
        counts={},
        manifest_rows={"crm_customers.csv": 3},
        reasons=reasons,
    )
    body = client.get(f"/ingestion/batches/{BAD}", headers=headers["admin"]).json()
    assert body["rejection_reasons"] == reasons
    assert body["validation_state"] == "NEEDS_REVIEW"
    assert body["loaded_rows_total"] == 0
    assert "tidak disimpan" in body["not_persisted_note"]


def test_unknown_batch_is_404(ctx):
    client, _, headers = ctx
    assert (
        client.get(
            f"/ingestion/batches/{'c' * 64}", headers=headers["admin"]
        ).status_code
        == 404
    )


def test_invalid_batch_id_is_rejected(ctx):
    client, _, headers = ctx
    assert client.get(
        "/ingestion/batches/..%2Fetc", headers=headers["admin"]
    ).status_code in {404, 422}
