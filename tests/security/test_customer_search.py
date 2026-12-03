from __future__ import annotations

import os
from uuid import uuid4

os.environ.setdefault("JWT_SECRET", "test-only-secret-that-is-long-enough-for-hmac")
os.environ.setdefault("DATABASE_URL", "sqlite://")

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from api.database import SQLITE_SCHEMA_TRANSLATE_MAP, Base, get_db
from api.main import app
from api.models import Customer, GoldenCustomer, Role, User
from api.security import hash_password


@pytest.fixture
def search_env():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    ).execution_options(schema_translate_map=SQLITE_SCHEMA_TRANSLATE_MAP)
    testing_session = sessionmaker(bind=engine, expire_on_commit=False)
    Base.metadata.create_all(engine)

    gid_a = str(uuid4())
    gid_b = str(uuid4())
    with testing_session() as db:
        analyst = Role(name="analyst")
        db.add(analyst)
        db.flush()
        db.add(
            User(
                email="search.analyst@example.com",
                password_hash=hash_password("StrongSearchPassword#2026"),
                roles=[analyst],
            )
        )
        db.add_all(
            [
                GoldenCustomer(
                    golden_customer_id=gid_a,
                    first_source_batch_id="batch-s1",
                    anchor_source_id="SINTETIS-A",
                    status="APPROVED",
                ),
                GoldenCustomer(
                    golden_customer_id=gid_b,
                    first_source_batch_id="batch-s1",
                    anchor_source_id="SINTETIS-B",
                    status="APPROVED",
                ),
            ]
        )
        db.flush()
        db.add_all(
            [
                Customer(
                    customer_code="SINTETIS-A",
                    full_name="SINTETIS Alpha",
                    email="alpha@example.com",
                    segment="ENTERPRISE",
                    golden_customer_id=gid_a,
                    is_demo=False,
                ),
                Customer(
                    customer_code="SINTETIS-B",
                    full_name="SINTETIS Beta",
                    email="beta@example.com",
                    segment="GROWTH",
                    golden_customer_id=gid_b,
                    is_demo=False,
                ),
                Customer(
                    customer_code="SINTETIS-C",
                    full_name="SINTETIS Gamma",
                    email="gamma@example.com",
                    segment="ENTERPRISE",
                    golden_customer_id=None,
                    is_demo=False,
                ),
                Customer(
                    customer_code="LEGACY-DEMO",
                    full_name="Hidden Demo Customer",
                    email="demo@example.com",
                    segment="ENTERPRISE",
                    is_demo=True,
                ),
            ]
        )
        db.commit()

    def override_get_db():
        with testing_session() as db:
            yield db

    app.dependency_overrides[get_db] = override_get_db
    app.state.audit_session_factory = testing_session
    with TestClient(app) as client:
        yield client, gid_a
    app.dependency_overrides.clear()
    del app.state.audit_session_factory


def test_customer_search_filters_pagination_and_auth(search_env) -> None:
    client, gid_a = search_env

    # Unauthorized access -> 401
    assert client.get("/customers?q=SINTETIS").status_code == 401

    login = client.post(
        "/auth/login",
        json={
            "email": "search.analyst@example.com",
            "password": "StrongSearchPassword#2026",
        },
    )
    assert login.status_code == 200
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}

    # Empty / whitespace query returns all non-demo customers (3, excluding is_demo=True)
    all_resp = client.get("/customers?q=%20%20%20", headers=headers)
    assert all_resp.status_code == 200
    assert len(all_resp.json()) == 3

    # Match by name / code
    match_name = client.get("/customers?q=Alpha", headers=headers)
    assert match_name.status_code == 200
    assert [c["customer_code"] for c in match_name.json()] == ["SINTETIS-A"]

    # Match by Golden ID
    match_gid = client.get(f"/customers?q={gid_a[:12]}", headers=headers)
    assert match_gid.status_code == 200
    assert [c["customer_code"] for c in match_gid.json()] == ["SINTETIS-A"]

    # Match by numeric database ID
    target_id = match_gid.json()[0]["id"]
    match_id = client.get(f"/customers?q={target_id}", headers=headers)
    assert match_id.status_code == 200
    assert any(c["id"] == target_id for c in match_id.json())

    # No match returns empty list
    no_match = client.get("/customers?q=NONEXISTENT_999", headers=headers)
    assert no_match.status_code == 200
    assert no_match.json() == []

    # Combined segment filter + search
    combo = client.get("/customers?q=SINTETIS&segment=GROWTH", headers=headers)
    assert combo.status_code == 200
    assert [c["customer_code"] for c in combo.json()] == ["SINTETIS-B"]

    # Pagination via limit & offset
    page1 = client.get("/customers?limit=2&offset=0", headers=headers)
    page2 = client.get("/customers?limit=2&offset=2", headers=headers)
    assert page1.status_code == 200 and len(page1.json()) == 2
    assert page2.status_code == 200 and len(page2.json()) == 1
    assert {c["id"] for c in page1.json()}.isdisjoint({c["id"] for c in page2.json()})


def test_fixture_customer_sample_returns_exact_100_unique_non_pii_records(
    search_env,
):
    client, _ = search_env

    # Requires authentication
    assert client.get("/customers/fixture-sample").status_code == 401

    login = client.post(
        "/auth/login",
        json={
            "email": "search.analyst@example.com",
            "password": "StrongSearchPassword#2026",
        },
    )
    assert login.status_code == 200
    assert login.json()["user"]["email"] == "search.analyst@example.com"
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}

    full = client.get("/customers/fixture-sample?limit=100&offset=0", headers=headers)
    assert full.status_code == 200
    body = full.json()
    assert body["catalog_total"] == 100
    assert body["total"] == 100
    assert len(body["items"]) == 100

    ids = [item["crm_customer_id"] for item in body["items"]]
    assert len(set(ids)) == 100
    for item in body["items"]:
        assert not item["full_name"].upper().startswith("SINTETIS")
        assert "phone_raw" not in item
        assert "email_raw" not in item
        assert "email" not in item
        assert item["ltv"] is None

    # Pagination 10 per page
    p1 = client.get(
        "/customers/fixture-sample?limit=10&offset=0", headers=headers
    ).json()
    p2 = client.get(
        "/customers/fixture-sample?limit=10&offset=10", headers=headers
    ).json()
    assert len(p1["items"]) == 10 and len(p2["items"]) == 10
    assert {x["crm_customer_id"] for x in p1["items"]}.isdisjoint(
        {x["crm_customer_id"] for x in p2["items"]}
    )

    # Search by exact first customer name
    first_name = body["items"][0]["full_name"]
    matched = client.get(
        "/customers/fixture-sample",
        params={"q": first_name, "limit": 100},
        headers=headers,
    ).json()
    assert matched["total"] >= 1
    assert any(x["crm_customer_id"] == ids[0] for x in matched["items"])
