"""PostgreSQL integration test for deterministic 100-customer CSV ingest & API serving."""

from __future__ import annotations

import csv
import io
import os

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

import api.audit as audit_module
from api.database import get_db
from api.main import app
from api.models import Role, User
from api.security import create_access_token, hash_password
from scripts.ingest_crm_csv_100 import (
    SELECTION_METHOD,
    ingest_selected_100,
    validate_and_select_100,
)

POSTGRES_URL = os.getenv("VTEKI_TEST_POSTGRES_URL")


@pytest.mark.skipif(not POSTGRES_URL, reason="VTEKI_TEST_POSTGRES_URL is not set")
def test_postgres_deterministic_100_csv_ingest_idempotent_and_api_verified(tmp_path):
    assert POSTGRES_URL is not None
    csv_path = tmp_path / "synthetic_120_ci.csv"
    lines = [
        "crm_customer_id,full_name,phone_raw,email_raw,birth_month,gender,city,member_code,membership_tier,join_date,preferred_branch_code,status,source_updated_at"
    ]
    for i in range(120, 0, -1):
        cid = f"PGCSV-{i:04d}"
        lines.append(
            f"{cid},PG Customer {i:04d},08120000{i:04d},pg{i:04d}@example.com,5,M,Jakarta,M{i:04d},GOLD,2025-01-15,PG01,ACTIVE,2026-10-01T12:00:00Z"
        )
    csv_path.write_text("\n".join(lines) + "\n", encoding="utf-8")

    summary = validate_and_select_100(csv_path)
    assert summary.source_row_count == 120
    assert summary.selected_count == 100
    assert summary.selection_method == SELECTION_METHOD
    assert summary.selected_rows[0]["crm_customer_id"] == "PGCSV-0001"
    assert summary.selected_rows[-1]["crm_customer_id"] == "PGCSV-0100"

    engine = create_engine(POSTGRES_URL)
    factory = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    batch_id = f"pg-ci-100-{summary.source_sha256[:12]}"

    def override_get_db():
        with factory() as session:
            yield session

    prev_audit_session = audit_module.SessionLocal
    app.dependency_overrides[get_db] = override_get_db
    audit_module.SessionLocal = factory

    try:
        with factory() as db:
            first = ingest_selected_100(db, summary, batch_id=batch_id)
            assert first["selected_count"] == 100
            assert first["inserted_source"] == 100
            assert first["inserted_snapshots"] == 100
            assert first["inserted_core"] == 100
            assert first["identity_status"] == "PROVISIONAL"

            # Re-running is idempotent and creates 0 duplicates.
            second = ingest_selected_100(db, summary, batch_id=batch_id)
            assert second["inserted_source"] == 0
            assert second["inserted_snapshots"] == 0
            assert second["inserted_core"] == 0

            role = db.query(Role).filter_by(name="analyst").first()
            if role is None:
                role = Role(name="analyst")
                db.add(role)
                db.flush()
            user = db.query(User).filter_by(email="pg.csv.analyst@example.com").first()
            if user is None:
                user = User(
                    email="pg.csv.analyst@example.com",
                    password_hash=hash_password("PG-CSV-Analyst-123!"),
                    is_active=True,
                )
                user.roles.append(role)
                db.add(user)
                db.commit()
                db.refresh(user)
            headers = {"Authorization": f"Bearer {create_access_token(user)}"}

        client = TestClient(app)
        page_res = client.get(
            f"/customers/golden/page?source_batch_id={batch_id}&limit=100",
            headers=headers,
        )
        assert page_res.status_code == 200
        assert page_res.json()["total"] == 100
        assert all(
            item["identity_status"] == "PROVISIONAL"
            for item in page_res.json()["items"]
        )

        sum_res = client.get(
            f"/customers/golden/summary?source_batch_id={batch_id}",
            headers=headers,
        )
        assert sum_res.status_code == 200
        assert sum_res.json()["total"] == 100

        exp_res = client.get(
            f"/customers/golden/export?source_batch_id={batch_id}&limit=200",
            headers=headers,
        )
        assert exp_res.status_code == 200
        assert exp_res.headers["content-type"].startswith("text/csv")
        assert len(list(csv.DictReader(io.StringIO(exp_res.text)))) == 100

        search_res = client.get("/customers?q=PGCSV-0001", headers=headers)
        assert search_res.status_code == 200
        found = search_res.json()
        assert len(found) == 1
        assert found[0]["ltv"] is None
        assert found[0]["churn_risk"] is None
    finally:
        app.dependency_overrides.clear()
        audit_module.SessionLocal = prev_audit_session
        # Clean up isolated CI test rows so downstream Schemathesis starts clean.
        with engine.begin() as conn:
            conn.execute(
                text("DELETE FROM core.customers WHERE customer_code LIKE 'PGCSV-%'")
            )
            conn.execute(
                text(
                    "DELETE FROM customer360.profile_snapshots WHERE source_batch_id = :b"
                ),
                {"b": batch_id},
            )
            conn.execute(
                text(
                    "DELETE FROM identity.source_identity_mapping WHERE source_batch_id = :b"
                ),
                {"b": batch_id},
            )
            conn.execute(
                text(
                    "DELETE FROM identity.golden_customers WHERE first_source_batch_id = :b"
                ),
                {"b": batch_id},
            )
            conn.execute(
                text("DELETE FROM source.crm_customers WHERE source_batch_id = :b"),
                {"b": batch_id},
            )
            conn.execute(
                text("DELETE FROM source.branches WHERE source_batch_id = :b"),
                {"b": batch_id},
            )
            conn.execute(
                text("DELETE FROM stg.ingestion_batches WHERE batch_id = :b"),
                {"b": batch_id},
            )
            conn.execute(
                text(
                    "DELETE FROM core.user_roles WHERE user_id IN "
                    "(SELECT id FROM core.users WHERE email = 'pg.csv.analyst@example.com')"
                )
            )
            conn.execute(
                text(
                    "DELETE FROM core.users WHERE email = 'pg.csv.analyst@example.com'"
                )
            )
        engine.dispose()
