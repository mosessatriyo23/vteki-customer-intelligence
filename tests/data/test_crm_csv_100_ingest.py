"""Tests for deterministic 100-customer CSV validation, ingest, provenance, and API serving."""

from __future__ import annotations

import csv
import io
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import api.audit as audit_module
import services.data.ingestion.source_tables  # noqa: F401
from api.database import SQLITE_SCHEMA_TRANSLATE_MAP, Base, get_db
from api.main import app
from api.models import IngestionBatch, ModelPredictionRun, Role, User
from api.security import create_access_token, hash_password
from scripts.ingest_crm_csv_100 import (
    SELECTION_METHOD,
    ingest_selected_100,
    validate_and_select_100,
)

ROOT_CSV = Path(__file__).resolve().parents[2] / "crm_customers.csv"


def _make_isolated_client():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
        execution_options={"schema_translate_map": SQLITE_SCHEMA_TRANSLATE_MAP},
    )
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, autoflush=False, autocommit=False)

    def override_get_db():
        with factory() as session:
            yield session

    app.dependency_overrides[get_db] = override_get_db
    audit_module.SessionLocal = factory

    with factory() as db:
        role = Role(name="analyst")
        db.add(role)
        db.flush()
        user = User(
            email="csv.analyst@example.com",
            password_hash=hash_password("CSV-Analyst-Pass-123!"),
            is_active=True,
        )
        user.roles.append(role)
        db.add(user)
        db.commit()
        db.refresh(user)
        headers = {"Authorization": f"Bearer {create_access_token(user)}"}
    return TestClient(app), factory, headers


def test_validate_and_select_100_rejects_duplicate_ids(tmp_path):
    bad_csv = tmp_path / "dup.csv"
    bad_csv.write_text(
        "crm_customer_id,full_name,birth_month,gender,city,join_date,preferred_branch_code,status,source_updated_at\n"
        "C1,Alpha,1,M,Jakarta,2025-01-01,JKT01,ACTIVE,2026-01-01T00:00:00Z\n"
        "C1,Beta,2,F,Jakarta,2025-01-02,JKT01,ACTIVE,2026-01-02T00:00:00Z\n",
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="Duplicate crm_customer_id"):
        validate_and_select_100(bad_csv, limit=2)


@pytest.mark.skipif(not ROOT_CSV.is_file(), reason="Root crm_customers.csv not present")
def test_root_crm_customers_csv_deterministic_100_ingest_and_api_verification():
    summary = validate_and_select_100(ROOT_CSV)
    assert summary.source_row_count == 2440
    assert summary.selected_count == 100
    assert summary.selection_method == SELECTION_METHOD
    assert len(summary.source_sha256) == 64

    # Determinism check: repeating selection yields identical ordered IDs.
    summary_repeat = validate_and_select_100(ROOT_CSV)
    assert [r["crm_customer_id"] for r in summary.selected_rows] == [
        r["crm_customer_id"] for r in summary_repeat.selected_rows
    ]

    client, factory, headers = _make_isolated_client()
    try:
        with factory() as db:
            result = ingest_selected_100(db, summary)
            assert result["selected_count"] == 100
            assert result["inserted_source"] == 100
            assert result["inserted_snapshots"] == 100
            assert result["inserted_core"] == 100
            assert result["identity_status"] == "PROVISIONAL"

            batch = db.get(IngestionBatch, result["batch_id"])
            assert batch is not None
            assert batch.manifest_payload["source_sha256"] == summary.source_sha256
            assert batch.manifest_payload["selection_method"] == SELECTION_METHOD
            assert db.query(ModelPredictionRun).count() == 0

        batch_id = result["batch_id"]

        # Golden Customer page & summary return exact 100 PROVISIONAL snapshots.
        page_res = client.get(
            f"/customers/golden/page?source_batch_id={batch_id}&limit=100",
            headers=headers,
        )
        assert page_res.status_code == 200
        page_body = page_res.json()
        assert page_body["total"] == 100
        assert len(page_body["items"]) == 100
        assert all(
            item["identity_status"] == "PROVISIONAL" for item in page_body["items"]
        )
        assert all(
            item["identity_mapping_status"] == "MAPPED_CRM"
            for item in page_body["items"]
        )

        sum_res = client.get(
            f"/customers/golden/summary?source_batch_id={batch_id}",
            headers=headers,
        )
        assert sum_res.status_code == 200
        assert sum_res.json()["total"] == 100

        # Golden CSV export matches exact 100 rows.
        exp_res = client.get(
            f"/customers/golden/export?source_batch_id={batch_id}&limit=200",
            headers=headers,
        )
        assert exp_res.status_code == 200
        assert exp_res.headers["content-type"].startswith("text/csv")
        csv_rows = list(csv.DictReader(io.StringIO(exp_res.text)))
        assert len(csv_rows) == 100

        # Core Customer 360 search & filter return 100 rows with NULL CLV/churn (fail-closed).
        cust_res = client.get("/customers?limit=200", headers=headers)
        assert cust_res.status_code == 200
        customers = cust_res.json()
        assert len(customers) == 100
        assert all(c["ltv"] is None and c["churn_risk"] is None for c in customers)

        first_code = summary.selected_rows[0]["crm_customer_id"]
        search_res = client.get(f"/customers?q={first_code}", headers=headers)
        assert search_res.status_code == 200
        assert [c["customer_code"] for c in search_res.json()] == [first_code]
    finally:
        app.dependency_overrides.clear()
