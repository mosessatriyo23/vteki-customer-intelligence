"""Tests for minimal read-only source CRM name projection on /customers/golden."""

from __future__ import annotations

from datetime import date, datetime, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from api.database import Base, get_db
from api.main import app
from api.models import (
    Customer,
    GoldenCustomer,
    IngestionBatch,
    ProfileSnapshot,
    RegistryVersion,
    RFMLifecycleSnapshot,
    Role,
    SourceIdentityMapping,
    User,
)
from api.security import hash_password
from services.data.ingestion.source_tables import SOURCE_TABLES


@pytest.fixture()
def golden_projection_client(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("JWT_SECRET", "test-jwt-secret-golden-projection-32bytes")
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
        execution_options={
            "schema_translate_map": {
                "core": None,
                "stg": None,
                "feat": None,
                "ml": None,
                "dec": None,
                "act": None,
                "msr": None,
                "gov": None,
                "source": None,
                "identity": None,
                "customer360": None,
                "segmentation": None,
            }
        },
    )
    Base.metadata.create_all(engine)
    TestingSession = sessionmaker(bind=engine, autoflush=False, autocommit=False)

    now = datetime(2026, 9, 6, 16, 59, 59, tzinfo=timezone.utc)
    batch_id = "batch-demo100-projection-test"
    registry_ver = "synthetic-demo100-test"

    with TestingSession() as db:
        role = Role(name="analyst")
        user = User(
            email="golden.analyst@example.com",
            password_hash=hash_password("GoldenTestPass#2026"),
            is_active=True,
            roles=[role],
        )
        db.add_all([role, user])
        db.flush()

        db.add(
            IngestionBatch(
                batch_id=batch_id,
                schema_version="2.0.0",
                as_of_date=date(2026, 9, 6),
                status="LOADED",
                loaded_at=now,
            )
        )
        db.add(
            RegistryVersion(
                version_tag=registry_ver,
                algorithm="v1.1",
                created_at=now,
            )
        )
        db.flush()

        db.execute(
            SOURCE_TABLES["branches"]
            .insert()
            .values(
                branch_code="BR01",
                branch_name="Klinik Pusat",
                city="Jakarta",
                region="Jawa",
                active_flag=True,
                source_batch_id=batch_id,
                created_at=now,
            )
        )
        db.execute(
            SOURCE_TABLES["crm_customers"]
            .insert()
            .values(
                crm_customer_id="CRM-GEN-0001",
                full_name="Sari Wulandari",
                phone_raw="+6281111111111",
                email_raw="sari.secret@example.invalid",
                birth_month=5,
                gender="F",
                city="Jakarta",
                member_code="MEM-001",
                membership_tier="GOLD",
                join_date=date(2025, 1, 10),
                preferred_branch_code="BR01",
                status="ACTIVE",
                source_updated_at=now,
                source_batch_id=batch_id,
                created_at=now,
            )
        )

        db.add_all(
            [
                GoldenCustomer(
                    golden_customer_id="golden-mapped-0001",
                    first_source_batch_id=batch_id,
                    anchor_source_id="CRM-GEN-0001",
                    status="PROVISIONAL",
                    created_at=now,
                ),
                GoldenCustomer(
                    golden_customer_id="golden-unlinked-0002",
                    first_source_batch_id=batch_id,
                    anchor_source_id="CRM-GEN-0002",
                    status="PROVISIONAL",
                    created_at=now,
                ),
            ]
        )
        db.flush()

        db.add(
            SourceIdentityMapping(
                source_customer_id="CRM-GEN-0001",
                golden_customer_id="golden-mapped-0001",
                registry_version=registry_ver,
                source_batch_id=batch_id,
                assignment_type="AUTO_MATCH",
                assigned_at=now,
            )
        )
        db.add_all(
            [
                ProfileSnapshot(
                    golden_customer_id="golden-mapped-0001",
                    cutoff_at=now,
                    generated_at=now,
                    identity_registry_version=registry_ver,
                    rule_version="c360-v1",
                    source_batch_id=batch_id,
                    identity_status="PROVISIONAL",
                    source_identity_count=1,
                    first_join_date=date(2025, 1, 10),
                    transaction_count=4,
                    retained_revenue=2500000,
                    visit_count=3,
                    renewal_count=1,
                ),
                ProfileSnapshot(
                    golden_customer_id="golden-unlinked-0002",
                    cutoff_at=now,
                    generated_at=now,
                    identity_registry_version=registry_ver,
                    rule_version="c360-v1",
                    source_batch_id=batch_id,
                    identity_status="PROVISIONAL",
                    source_identity_count=0,
                    first_join_date=date(2025, 1, 10),
                    transaction_count=0,
                    retained_revenue=0,
                    visit_count=0,
                    renewal_count=0,
                ),
                RFMLifecycleSnapshot(
                    golden_customer_id="golden-mapped-0001",
                    cutoff_at=now,
                    generated_at=now,
                    identity_registry_version=registry_ver,
                    rule_version="rfm-v1",
                    source_batch_id=batch_id,
                    identity_status="PROVISIONAL",
                    recency_days=10,
                    frequency=4,
                    monetary=2500000,
                    r_score=5,
                    f_score=5,
                    m_score=5,
                    tenure_days=200,
                    transactions_60d=2,
                    transactions_90d=3,
                    revenue_90d=1500000,
                    lifecycle="Active",
                    rfm_code="555",
                ),
            ]
        )
        db.commit()

    def override_get_db():
        db = TestingSession()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    try:
        with TestClient(app) as client:
            yield client, TestingSession
    finally:
        app.dependency_overrides.clear()
        engine.dispose()


def test_golden_source_name_projection_read_only_and_rbac(
    golden_projection_client,
) -> None:
    client, session_factory = golden_projection_client

    # RBAC: unauthenticated rejected
    assert client.get("/customers/golden").status_code == 401

    login = client.post(
        "/auth/login",
        json={
            "email": "golden.analyst@example.com",
            "password": "GoldenTestPass#2026",
        },
    )
    assert login.status_code == 200
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}

    resp = client.get("/customers/golden?limit=50", headers=headers)
    assert resp.status_code == 200
    payload = resp.json()
    by_id = {row["golden_customer_id"]: row for row in payload}

    mapped = by_id["golden-mapped-0001"]
    assert mapped["crm_customer_name"] == "Sari Wulandari"
    assert mapped["crm_customer_code"] == "CRM-GEN-0001"
    assert mapped["identity_mapping_status"] == "MAPPED_SOURCE"
    assert mapped["identity_status"] == "PROVISIONAL"
    assert mapped["transaction_count"] == 4
    assert mapped["retained_revenue"] == 2500000
    assert mapped["visit_count"] == 3
    assert mapped["renewal_count"] == 1
    assert mapped["lifecycle"] == "Active"
    assert mapped["rfm_code"] == "555"
    # No phone/email PII projected into response
    serialized_text = str(mapped)
    assert "+6281111111111" not in serialized_text
    assert "sari.secret@example.invalid" not in serialized_text

    unlinked = by_id["golden-unlinked-0002"]
    assert unlinked["crm_customer_name"] is None
    assert unlinked["crm_customer_code"] is None
    assert unlinked["identity_mapping_status"] == "UNLINKED"

    # Must NEVER silently copy snapshots into core.customers
    with session_factory() as db:
        assert db.scalars(select(Customer)).all() == []


@pytest.mark.parametrize(
    "raw_batch_param",
    [
        "%00",
        "batch-demo100%00suffix",
        "%00prefix",
        "batch%0d%0ainjected",
    ],
)
def test_golden_source_batch_id_rejects_null_byte_with_422_no_500_no_write(
    golden_projection_client,
    raw_batch_param: str,
) -> None:
    """P0 regression: source_batch_id containing NUL (%00) or control chars must
    return HTTP 422 validation error, never HTTP 500, and never write to DB.
    """
    client, session_factory = golden_projection_client

    login = client.post(
        "/auth/login",
        json={
            "email": "golden.analyst@example.com",
            "password": "GoldenTestPass#2026",
        },
    )
    assert login.status_code == 200
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}

    with session_factory() as db:
        before_profiles = len(db.scalars(select(ProfileSnapshot)).all())
        before_customers = len(db.scalars(select(Customer)).all())

    resp = client.get(
        f"/customers/golden?source_batch_id={raw_batch_param}",
        headers=headers,
    )
    assert resp.status_code == 422
    assert resp.status_code != 500
    detail = resp.json().get("detail")
    assert isinstance(detail, list) and len(detail) >= 1

    with session_factory() as db:
        assert len(db.scalars(select(ProfileSnapshot)).all()) == before_profiles
        assert len(db.scalars(select(Customer)).all()) == before_customers
