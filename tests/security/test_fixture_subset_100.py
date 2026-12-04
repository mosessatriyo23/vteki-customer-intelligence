"""Tests verifying consistent 100-customer subset from 2,440-record fixture CSV."""

from __future__ import annotations

import csv
from pathlib import Path

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from api.customers import (
    FIXTURE_CUSTOMERS_PATH,
    _ensure_fixture_customers_available,
)
from api.database import SQLITE_SCHEMA_TRANSLATE_MAP, Base, get_db
from api.main import app
from api.models import Role, User
from api.security import hash_password


@pytest.fixture()
def fixture_client():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
        execution_options={"schema_translate_map": SQLITE_SCHEMA_TRANSLATE_MAP},
    )
    Base.metadata.create_all(bind=engine)
    session_local = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)

    with session_local() as db:
        role = Role(name="analyst")
        db.add(role)
        db.flush()
        db.add(
            User(
                email="fixture.analyst@example.com",
                password_hash=hash_password("FixtureTestPass#2026"),
                roles=[role],
            )
        )
        db.commit()

    def override_get_db():
        with session_local() as db:
            yield db

    app.dependency_overrides[get_db] = override_get_db
    app.state.audit_session_factory = session_local
    try:
        yield TestClient(app)
    finally:
        app.dependency_overrides.clear()
        if hasattr(app.state, "audit_session_factory"):
            delattr(app.state, "audit_session_factory")
        engine.dispose()


def _load_raw_csv_ids(path: Path) -> list[str]:
    with path.open("r", encoding="utf-8", newline="") as handle:
        return [
            (row.get("crm_customer_id") or "").strip()
            for row in csv.DictReader(handle)
            if (row.get("crm_customer_id") or "").strip()
        ]


def test_fixture_subset_100_contract_search_filter_detail_and_rbac(
    fixture_client: TestClient,
) -> None:
    raw_ids = _load_raw_csv_ids(FIXTURE_CUSTOMERS_PATH)
    assert len(raw_ids) == 2440

    # RBAC: unauthenticated rejected with 401
    assert fixture_client.get("/customers/fixture-sample").status_code == 401

    login = fixture_client.post(
        "/auth/login",
        json={
            "email": "fixture.analyst@example.com",
            "password": "FixtureTestPass#2026",
        },
    )
    assert login.status_code == 200
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}

    # Backend enforces max 100; requesting 2440 or 101 is rejected with 422
    assert (
        fixture_client.get(
            "/customers/fixture-sample?limit=2440", headers=headers
        ).status_code
        == 422
    )
    assert (
        fixture_client.get(
            "/customers/fixture-sample?limit=101", headers=headers
        ).status_code
        == 422
    )

    resp = fixture_client.get("/customers/fixture-sample?limit=100", headers=headers)
    assert resp.status_code == 200
    body = resp.json()
    assert body["source_total"] == 2440
    assert body["catalog_total"] == 100
    assert body["total"] == 100
    assert len(body["items"]) == 100

    returned_ids = [item["crm_customer_id"] for item in body["items"]]
    assert len(set(returned_ids)) == 100
    assert returned_ids == raw_ids[:100]
    assert all("SINTETIS" not in item["full_name"].upper() for item in body["items"])

    # Customer 360 detail inside subset returns 200; row #150 outside subset returns 404
    first_id = returned_ids[0]
    outside_id = raw_ids[150]
    detail_ok = fixture_client.get(
        f"/customers/fixture-sample/{first_id}", headers=headers
    )
    assert detail_ok.status_code == 200
    assert detail_ok.json()["crm_customer_id"] == first_id

    detail_outside = fixture_client.get(
        f"/customers/fixture-sample/{outside_id}", headers=headers
    )
    assert detail_outside.status_code == 404

    # Search only processes the 100-customer subset (ID outside subset returns 0)
    search_outside = fixture_client.get(
        f"/customers/fixture-sample?q={outside_id}&limit=100", headers=headers
    )
    assert search_outside.status_code == 200
    assert search_outside.json()["total"] == 0
    assert search_outside.json()["items"] == []

    # Segment filter only processes the 100-customer subset
    first_segment = body["items"][0]["segment"]
    seg_resp = fixture_client.get(
        f"/customers/fixture-sample?segment={first_segment}&limit=100", headers=headers
    )
    assert seg_resp.status_code == 200
    seg_body = seg_resp.json()
    assert seg_body["total"] > 0
    assert seg_body["total"] <= 100
    assert all(item["segment"] == first_segment for item in seg_body["items"])


def test_fixture_customer_routes_are_disabled_in_production(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("VERCEL", "1")

    with pytest.raises(HTTPException) as error:
        _ensure_fixture_customers_available()

    assert error.value.status_code == 404
