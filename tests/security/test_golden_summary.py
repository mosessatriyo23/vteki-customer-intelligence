"""Exact whole-scope Golden aggregates, independent of legacy list limits."""

import os
from datetime import date, datetime, timedelta

os.environ["JWT_SECRET"] = "test-only-secret-that-is-long-enough-for-hmac"
os.environ["DATABASE_URL"] = "sqlite://"

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from api.database import SQLITE_SCHEMA_TRANSLATE_MAP, Base, get_db
from api.main import app
from api.models import GoldenCustomer, ProfileSnapshot, RFMLifecycleSnapshot, Role, User
from api.security import hash_password

CUTOFF = datetime(2026, 9, 6)
GENERATED = datetime(2026, 9, 7)


def profile(golden_id, **overrides):
    values = dict(
        golden_customer_id=golden_id,
        cutoff_at=CUTOFF,
        generated_at=GENERATED,
        identity_registry_version="v1",
        source_batch_id="batch-a",
        rule_version="profile-v1",
        identity_status="PROVISIONAL",
        source_identity_count=1,
        first_join_date=date(2026, 1, 1),
        transaction_count=3,
        retained_revenue=3_000_000_000,
        visit_count=2,
        renewal_count=1,
    )
    return ProfileSnapshot(**(values | overrides))


def segment(golden_id, **overrides):
    values = dict(
        golden_customer_id=golden_id,
        cutoff_at=CUTOFF,
        generated_at=GENERATED,
        identity_registry_version="v1",
        source_batch_id="batch-a",
        rule_version="rfm-v1",
        identity_status="REJECTED",  # RFM status does not constrain the match.
        frequency=999,
        monetary=999,
        r_score=4,
        f_score=4,
        m_score=4,
        rfm_code="444",
        tenure_days=200,
        transactions_60d=1,
        transactions_90d=2,
        revenue_90d=999,
        lifecycle="LOYAL",
    )
    return RFMLifecycleSnapshot(**(values | overrides))


@pytest.fixture
def summary_client():
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    ).execution_options(schema_translate_map=SQLITE_SCHEMA_TRANSLATE_MAP)
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    with factory.begin() as db:
        password = hash_password("correct-horse-battery")
        for name in ("admin", "analyst", "campaign_manager", "operator", "no-role"):
            roles = [] if name == "no-role" else [Role(name=name)]
            db.add(
                User(email=f"{name}@example.com", password_hash=password, roles=roles)
            )

    def override_db():
        with factory() as db:
            yield db

    app.dependency_overrides[get_db] = override_db
    app.state.audit_session_factory = factory
    with TestClient(app) as client:
        yield client, factory, engine
    app.dependency_overrides.clear()
    del app.state.audit_session_factory
    Base.metadata.drop_all(engine)
    engine.dispose()


def headers(client, role="admin"):
    login = client.post(
        "/auth/login",
        json={"email": f"{role}@example.com", "password": "correct-horse-battery"},
    )
    assert login.status_code == 200
    return {"Authorization": f"Bearer {login.json()['access_token']}"}


def add_identity(db, golden_id, status="PROVISIONAL"):
    db.add(
        GoldenCustomer(
            golden_customer_id=golden_id,
            first_source_batch_id="batch-a",
            anchor_source_id=golden_id,
            status=status,
        )
    )
    db.flush()


@pytest.mark.parametrize("size", [1, 100, 200, 205])
def test_summary_whole_dataset_exact_sums_and_single_statement(summary_client, size):
    client, factory, engine = summary_client
    with factory.begin() as db:
        for i in range(size):
            gid = f"golden-{i}"
            add_identity(db, gid)
            db.add(profile(gid))
            if i < 100:
                db.add(segment(gid))
    auth = headers(client)
    statements = []

    def capture(conn, cursor, statement, parameters, context, executemany):
        if "profile_snapshots" in statement:
            statements.append(statement)

    event.listen(engine, "before_cursor_execute", capture)
    try:
        response = client.get("/customers/golden/summary", headers=auth)
    finally:
        event.remove(engine, "before_cursor_execute", capture)
    assert response.status_code == 200, response.text

    def buckets(key, value):
        result = [{key: value, "count": min(size, 100)}]
        if size > 100:
            result.append({key: None, "count": size - 100})
        return sorted(result, key=lambda row: (-row["count"], row[key] is None))

    assert response.json() == {
        "filters": {"source_batch_id": None, "identity_status": None},
        "source_projection_status": "not_used",
        "total": size,
        "transaction_count": size * 3,
        "retained_revenue": size * 3_000_000_000,
        "visit_count": size * 2,
        "renewal_count": size,
        "identity_status_counts": [{"identity_status": "PROVISIONAL", "count": size}],
        "lifecycle_counts": buckets("lifecycle", "LOYAL"),
        "rfm_counts": buckets("rfm_code", "444"),
    }
    assert len(statements) == 1  # one database snapshot for totals and all buckets
    assert "crm_customers" not in statements[0]
    legacy = client.get("/customers/golden?limit=200", headers=auth)
    assert len(legacy.json()) == min(size, 200)


def test_summary_ranking_before_filters_and_exact_latest_rfm(summary_client):
    client, factory, _ = summary_client
    with factory.begin() as db:
        add_identity(db, "shared")
        db.add_all(
            [
                profile("shared"),
                profile(
                    "shared",
                    rule_version="profile-v2",
                    generated_at=GENERATED + timedelta(seconds=1),
                    transaction_count=7,
                ),
                profile(
                    "shared",
                    rule_version="profile-v3",
                    generated_at=GENERATED + timedelta(seconds=1),
                    transaction_count=11,
                ),
                profile(
                    "shared",
                    rule_version="profile-new",
                    source_batch_id="batch-b",
                    cutoff_at=CUTOFF + timedelta(days=1),
                    identity_status="APPROVED",
                    transaction_count=99,
                ),
                segment(
                    "shared",
                    rule_version="rfm-old",
                    generated_at=GENERATED - timedelta(days=1),
                    lifecycle="OLD",
                ),
                segment("shared"),
                segment(
                    "shared", rule_version="rfm-tie", lifecycle="WINNER", rfm_code="555"
                ),
                segment(
                    "shared",
                    rule_version="wrong-batch",
                    source_batch_id="batch-b",
                    generated_at=GENERATED + timedelta(days=2),
                    lifecycle="WRONG",
                ),
                segment(
                    "shared",
                    rule_version="wrong-registry",
                    identity_registry_version="v2",
                    generated_at=GENERATED + timedelta(days=2),
                    lifecycle="WRONG",
                ),
                segment(
                    "shared",
                    rule_version="wrong-cutoff",
                    cutoff_at=CUTOFF - timedelta(days=1),
                    generated_at=GENERATED + timedelta(days=2),
                    lifecycle="WRONG",
                ),
            ]
        )
        add_identity(db, "review", status="REVIEW_REQUIRED")
        db.add(
            profile("review", identity_status="REVIEW_REQUIRED", transaction_count=5)
        )
    auth = headers(client)

    def get(query=""):
        response = client.get(f"/customers/golden/summary{query}", headers=auth)
        assert response.status_code == 200, response.text
        return response.json()

    assert get()["transaction_count"] == 104
    scoped = get("?source_batch_id=batch-a&identity_status=PROVISIONAL")
    assert scoped["total"] == 1
    assert scoped["transaction_count"] == 11
    assert scoped["lifecycle_counts"] == [{"lifecycle": "WINNER", "count": 1}]
    assert scoped["rfm_counts"] == [{"rfm_code": "555", "count": 1}]
    assert scoped["filters"] == {
        "source_batch_id": "batch-a",
        "identity_status": "PROVISIONAL",
    }
    # Status is live from identity.golden_customers (PROVISIONAL): the latest snapshot of
    # the golden 'shared' (batch-b, 99) is in scope, not the old snapshot-status filter.
    assert get("?identity_status=PROVISIONAL")["transaction_count"] == 99
    assert get("?identity_status=REVIEW_REQUIRED")["transaction_count"] == 5
    assert get("?source_batch_id=batch-b")["lifecycle_counts"] == [
        {"lifecycle": None, "count": 1}
    ]
    assert (
        client.get(
            "/customers/golden?identity_status=REVIEW_REQUIRED", headers=auth
        ).status_code
        == 422
    )


@pytest.mark.parametrize("role", ["admin", "analyst", "campaign_manager", "operator"])
def test_summary_empty_and_read_roles(summary_client, role):
    client, _, _ = summary_client
    response = client.get(
        "/customers/golden/summary?source_batch_id=unknown",
        headers=headers(client, role),
    )
    assert response.status_code == 200
    body = response.json()
    for key in (
        "total",
        "transaction_count",
        "retained_revenue",
        "visit_count",
        "renewal_count",
    ):
        assert body[key] == 0
    for key in ("identity_status_counts", "lifecycle_counts", "rfm_counts"):
        assert body[key] == []


def test_summary_auth_and_validation(summary_client):
    client, _, _ = summary_client
    assert client.get("/customers/golden/summary").status_code == 401
    assert (
        client.get(
            "/customers/golden/summary", headers=headers(client, "no-role")
        ).status_code
        == 403
    )
    auth = headers(client)
    for params in (
        {"source_batch_id": ""},
        {"source_batch_id": "bad batch"},
        {"source_batch_id": "x" * 129},
        {"identity_status": "review_required"},
        {"identity_status": ""},
    ):
        assert (
            client.get(
                "/customers/golden/summary", params=params, headers=auth
            ).status_code
            == 422
        )
    schema = client.get("/openapi.json").json()
    names = {
        p["name"]
        for p in schema["paths"]["/customers/golden/summary"]["get"]["parameters"]
    }
    assert names == {"source_batch_id", "identity_status"}
