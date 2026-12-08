"""Tests for GET /customers/golden/export CSV consistency, RBAC, and safety."""

from __future__ import annotations

import csv
import io
from datetime import date, datetime, timezone

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from api.database import SQLITE_SCHEMA_TRANSLATE_MAP, Base, get_db
from api.main import app
from api.models import Customer, ProfileSnapshot, RFMLifecycleSnapshot, Role, User
from api.security import create_access_token, hash_password


def _make_client():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
        execution_options={"schema_translate_map": SQLITE_SCHEMA_TRANSLATE_MAP},
    )
    Base.metadata.create_all(bind=engine)
    factory = sessionmaker(autocommit=False, autoflush=False, bind=engine)

    with factory() as db:
        role = Role(name="operator")
        db.add(role)
        db.flush()
        user = User(
            email="export.operator@example.com",
            password_hash=hash_password("Export-Operator-Pass-123!"),
            roles=[role],
        )
        db.add(user)
        db.commit()
        token = create_access_token(user)

    def override_get_db():
        db = factory()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    app.state.audit_session_factory = factory
    client = TestClient(app)
    headers = {"Authorization": f"Bearer {token}"}
    return client, factory, headers


def test_golden_export_matches_page_filters_and_neutralizes_csv_formulas():
    client, factory, headers = _make_client()
    try:
        assert client.get("/customers/golden/export").status_code == 401

        cutoff = datetime(2026, 11, 1, tzinfo=timezone.utc)
        with factory() as db:
            db.add(
                Customer(
                    customer_code="CRM-EXP-1",
                    full_name="=CMD('calc')",
                    email="exp1@example.com",
                    segment="AT_RISK",
                    golden_customer_id="golden-exp-1",
                    is_demo=False,
                )
            )
            db.add_all(
                [
                    ProfileSnapshot(
                        golden_customer_id="golden-exp-1",
                        cutoff_at=cutoff,
                        generated_at=cutoff,
                        identity_registry_version="v1",
                        rule_version="v1",
                        source_batch_id="batch-exp-a",
                        identity_status="APPROVED",
                        source_identity_count=1,
                        first_join_date=date(2025, 1, 10),
                        transaction_count=5,
                        retained_revenue=1_500_000,
                        visit_count=3,
                        renewal_count=1,
                    ),
                    ProfileSnapshot(
                        golden_customer_id="golden-exp-2",
                        cutoff_at=cutoff,
                        generated_at=cutoff,
                        identity_registry_version="v1",
                        rule_version="v1",
                        source_batch_id="batch-exp-b",
                        identity_status="PROVISIONAL",
                        source_identity_count=1,
                        first_join_date=date(2025, 2, 10),
                        transaction_count=2,
                        retained_revenue=400_000,
                        visit_count=1,
                        renewal_count=0,
                    ),
                ]
            )
            db.add(
                RFMLifecycleSnapshot(
                    golden_customer_id="golden-exp-1",
                    cutoff_at=cutoff,
                    generated_at=cutoff,
                    identity_registry_version="v1",
                    rule_version="v1",
                    source_batch_id="batch-exp-a",
                    identity_status="APPROVED",
                    recency_days=10,
                    frequency=5,
                    monetary=1_500_000,
                    r_score=4,
                    f_score=4,
                    m_score=5,
                    rfm_code="445",
                    tenure_days=180,
                    transactions_60d=2,
                    transactions_90d=3,
                    revenue_90d=900_000,
                    lifecycle="AT_RISK",
                )
            )
            db.commit()

        page = client.get(
            "/customers/golden/page?source_batch_id=batch-exp-a&identity_status=APPROVED",
            headers=headers,
        )
        assert page.status_code == 200
        page_items = page.json()["items"]
        assert len(page_items) == 1

        exported = client.get(
            "/customers/golden/export?source_batch_id=batch-exp-a&identity_status=APPROVED",
            headers=headers,
        )
        assert exported.status_code == 200
        assert exported.headers["content-type"].startswith("text/csv")

        rows = list(csv.DictReader(io.StringIO(exported.text)))
        assert len(rows) == 1
        row = rows[0]
        assert row["golden_customer_id"] == page_items[0]["golden_customer_id"]
        assert row["identity_status"] == "APPROVED"
        assert row["identity_mapping_status"] == "MAPPED_CRM"
        assert row["lifecycle"] == "AT_RISK"
        assert row["rfm_code"] == "445"
        assert row["retained_revenue"] == "1500000"
        # Formula injection neutralized with leading apostrophe
        assert row["crm_customer_name"] == "'=CMD('calc')"
        # No PII or fabricated ML columns
        assert "email" not in row
        assert "phone_raw" not in row
        assert "churn_score" not in row
        assert "clv" not in row
    finally:
        app.dependency_overrides.clear()
