"""Server-side Golden paging envelope: whole-scope totals, bounded queries."""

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
from api.models import (
    Customer,
    GoldenCustomer,
    ProfileSnapshot,
    RFMLifecycleSnapshot,
    Role,
    User,
)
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
def page_client():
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


def seed(factory, size):
    with factory.begin() as db:
        for i in range(size):
            gid = f"golden-{i:04d}"
            add_identity(db, gid)
            db.add(profile(gid, cutoff_at=CUTOFF - timedelta(days=i % 3)))
            if i < 100:
                db.add(segment(gid, cutoff_at=CUTOFF - timedelta(days=i % 3)))


def test_page_traverses_whole_dataset_without_duplicates_or_gaps(page_client):
    client, factory, _ = page_client
    seed(factory, 205)
    auth = headers(client)
    seen: list[str] = []
    for offset in range(0, 250, 50):
        response = client.get(
            f"/customers/golden/page?limit=50&offset={offset}", headers=auth
        )
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["total"] == 205
        assert body["limit"] == 50
        assert body["offset"] == offset
        assert body["filters"] == {"source_batch_id": None, "identity_status": None}
        assert body["source_projection_status"] == "available"
        assert len(body["items"]) == max(0, min(50, 205 - offset))
        seen.extend(item["golden_customer_id"] for item in body["items"])
    assert len(seen) == 205
    assert len(set(seen)) == 205
    assert set(seen) == {f"golden-{i:04d}" for i in range(205)}


def test_page_item_shape_matches_legacy_list_item(page_client):
    client, factory, _ = page_client
    seed(factory, 3)
    with factory.begin() as db:
        db.add(
            Customer(
                customer_code="CRM-1",
                full_name="Mapped Person",
                email="mapped@example.invalid",
                segment="test",
                golden_customer_id="golden-0000",
            )
        )
    auth = headers(client)
    legacy = client.get("/customers/golden?limit=200", headers=auth)
    assert legacy.status_code == 200
    page = client.get("/customers/golden/page?limit=200", headers=auth)
    assert page.status_code == 200
    assert page.json()["items"] == legacy.json()
    mapped = next(
        item
        for item in page.json()["items"]
        if item["golden_customer_id"] == "golden-0000"
    )
    assert mapped["identity_mapping_status"] == "MAPPED_CRM"
    assert mapped["crm_customer_name"] == "Mapped Person"
    assert mapped["lifecycle"] == "LOYAL"
    assert "phone_number" not in mapped


def test_page_default_order_is_cutoff_desc_then_golden_id_asc(page_client):
    client, factory, _ = page_client
    seed(factory, 205)
    auth = headers(client)
    response = client.get("/customers/golden/page?limit=200", headers=auth)
    items = response.json()["items"]
    keys = [(item["cutoff_at"], item["golden_customer_id"]) for item in items]
    assert keys == sorted(
        keys, key=lambda key: (-datetime.fromisoformat(key[0]).timestamp(), key[1])
    )


@pytest.mark.parametrize("limit", [1, 50, 100, 200])
def test_page_statement_count_is_bounded_independent_of_page_size(page_client, limit):
    client, factory, engine = page_client
    seed(factory, 205)
    auth = headers(client)
    statements: list[str] = []

    def capture(conn, cursor, statement, parameters, context, executemany):
        if "profile_snapshots" in statement or "crm_customers" in statement:
            statements.append(statement)

    event.listen(engine, "before_cursor_execute", capture)
    try:
        response = client.get(f"/customers/golden/page?limit={limit}", headers=auth)
    finally:
        event.remove(engine, "before_cursor_execute", capture)
    assert response.status_code == 200, response.text
    assert len(response.json()["items"]) == limit
    assert len(statements) <= 8, f"limit={limit} issued {len(statements)} statements"


def test_page_filters_apply_before_latest_snapshot_ranking(page_client):
    client, factory, _ = page_client
    with factory.begin() as db:
        add_identity(db, "shared")
        db.add_all(
            [
                profile("shared", transaction_count=3),
                profile(
                    "shared",
                    rule_version="profile-v2",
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
            ]
        )
        add_identity(db, "review", status="REVIEW_REQUIRED")
        db.add(
            profile("review", identity_status="REVIEW_REQUIRED", transaction_count=5)
        )
    auth = headers(client)

    def get(query):
        response = client.get(f"/customers/golden/page{query}", headers=auth)
        assert response.status_code == 200, response.text
        return response.json()

    unfiltered = get("")
    assert unfiltered["total"] == 2
    assert [item["transaction_count"] for item in unfiltered["items"]] == [99, 5]

    scoped = get("?source_batch_id=batch-a&identity_status=PROVISIONAL")
    assert scoped["total"] == 1
    assert scoped["items"][0]["transaction_count"] == 11
    assert scoped["items"][0]["source_batch_id"] == "batch-a"
    assert scoped["filters"] == {
        "source_batch_id": "batch-a",
        "identity_status": "PROVISIONAL",
    }

    review = get("?identity_status=REVIEW_REQUIRED")
    assert review["total"] == 1
    assert review["items"][0]["golden_customer_id"] == "review"
    assert review["items"][0]["identity_status"] == "REVIEW_REQUIRED"

    batch_b = get("?source_batch_id=batch-b")
    assert batch_b["total"] == 1
    assert batch_b["items"][0]["transaction_count"] == 99


def test_page_total_matches_summary_total_for_identical_filters(page_client):
    client, factory, _ = page_client
    seed(factory, 205)
    auth = headers(client)
    page = client.get("/customers/golden/page?limit=1", headers=auth).json()
    summary = client.get("/customers/golden/summary", headers=auth).json()
    assert page["total"] == summary["total"] == 205
    assert len(page["items"]) == 1


def test_page_empty_scope_and_offset_beyond_total(page_client):
    client, factory, _ = page_client
    seed(factory, 3)
    auth = headers(client)
    empty = client.get("/customers/golden/page?source_batch_id=unknown", headers=auth)
    assert empty.status_code == 200
    assert empty.json()["items"] == []
    assert empty.json()["total"] == 0
    beyond = client.get("/customers/golden/page?offset=100", headers=auth)
    assert beyond.status_code == 200
    assert beyond.json()["items"] == []
    assert beyond.json()["total"] == 3


@pytest.mark.parametrize("role", ["admin", "analyst", "campaign_manager", "operator"])
def test_page_allows_every_read_role(page_client, role):
    client, _, _ = page_client
    response = client.get("/customers/golden/page", headers=headers(client, role))
    assert response.status_code == 200


def test_page_auth_and_validation(page_client):
    client, _, _ = page_client
    assert client.get("/customers/golden/page").status_code == 401
    assert (
        client.get(
            "/customers/golden/page", headers=headers(client, "no-role")
        ).status_code
        == 403
    )
    auth = headers(client)
    for params in (
        {"limit": 0},
        {"limit": 201},
        {"limit": "abc"},
        {"offset": -1},
        {"offset": 2147483648},
        {"source_batch_id": ""},
        {"source_batch_id": "bad batch"},
        {"source_batch_id": "x" * 129},
        {"identity_status": "review_required"},
        {"identity_status": ""},
    ):
        assert (
            client.get(
                "/customers/golden/page", params=params, headers=auth
            ).status_code
            == 422
        ), params


def test_page_route_precedence_and_legacy_contracts_unchanged(page_client):
    client, factory, _ = page_client
    seed(factory, 3)
    auth = headers(client)
    page = client.get("/customers/golden/page", headers=auth)
    assert page.status_code == 200
    assert isinstance(page.json(), dict)  # not the /{golden_id} detail object
    assert "items" in page.json()
    assert client.get("/customers/golden/summary", headers=auth).status_code == 200
    detail = client.get("/customers/golden/golden-0000", headers=auth)
    assert detail.status_code == 200
    assert detail.json()["golden_customer_id"] == "golden-0000"
    assert client.get("/customers/golden/unknown-id", headers=auth).status_code == 404
    legacy = client.get("/customers/golden", headers=auth)
    assert legacy.status_code == 200
    assert isinstance(legacy.json(), list)
    assert len(legacy.json()) == 3
    assert (
        client.get(
            "/customers/golden?identity_status=REVIEW_REQUIRED", headers=auth
        ).status_code
        == 422
    )
    assert client.get("/customers/golden?limit=201", headers=auth).status_code == 422
    schema = client.get("/openapi.json").json()
    names = {
        p["name"]
        for p in schema["paths"]["/customers/golden/page"]["get"]["parameters"]
    }
    assert names == {"limit", "offset", "source_batch_id", "identity_status"}
