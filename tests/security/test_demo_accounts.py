from __future__ import annotations

import hashlib
import json
import os
from datetime import datetime, timezone
from uuid import uuid4

os.environ.setdefault("JWT_SECRET", "test-only-secret-that-is-long-enough-for-hmac")
os.environ.setdefault("DATABASE_URL", "sqlite://")

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from api.database import SQLITE_SCHEMA_TRANSLATE_MAP, Base, get_db
from api.demo_accounts import provision_demo_accounts
from api.main import app
from api.models import GoldenCustomer, Role, User
from api.security import hash_password, verify_password


@pytest.fixture
def demo_env():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    ).execution_options(schema_translate_map=SQLITE_SCHEMA_TRANSLATE_MAP)
    testing_session = sessionmaker(bind=engine, expire_on_commit=False)
    Base.metadata.create_all(engine)

    with testing_session() as db:
        for role_name in ("admin", "analyst", "operator", "campaign_manager"):
            db.add(Role(name=role_name))
        db.commit()

    def override_get_db():
        with testing_session() as db:
            yield db

    app.dependency_overrides[get_db] = override_get_db
    app.state.audit_session_factory = testing_session
    with TestClient(app) as test_client:
        yield test_client, testing_session
    app.dependency_overrides.clear()
    del app.state.audit_session_factory


def _login(client: TestClient, email: str, password: str) -> str:
    resp = client.post("/auth/login", json={"email": email, "password": password})
    assert resp.status_code == 200, resp.text
    return resp.json()["access_token"]


def _auth_headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


PASSWORDS = {
    "DEMO_ADMIN_PASSWORD": "AdminDemo100Pass#2026",
    "DEMO_ANALYST_PASSWORD": "AnalystDemo100Pass#2026",
    "DEMO_OPERATOR_PASSWORD": "OperatorDemo100Pass#2026",
    "DEMO_CAMPAIGN_MANAGER_PASSWORD": "CampaignDemo100Pass#2026",
}


def test_provision_four_official_demo_accounts_idempotent_and_preserves_existing(
    demo_env,
) -> None:
    _, testing_session = demo_env
    existing_password = "ExistingUnrelatedPassword#2026"
    with testing_session() as db:
        admin_role = db.query(Role).filter(Role.name == "admin").one()
        db.add(
            User(
                email="someone.else@example.com",
                password_hash=hash_password(existing_password),
                roles=[admin_role],
            )
        )
        db.commit()

        first_run = provision_demo_accounts(db, env=PASSWORDS)
        db.commit()
        assert [item["status"] for item in first_run] == ["created"] * 4
        assert [item["key"] for item in first_run] == [
            "admin",
            "analyst",
            "operator",
            "campaign_manager",
        ]

        second_run = provision_demo_accounts(db, env=PASSWORDS)
        assert [item["status"] for item in second_run] == ["exists_skipped"] * 4
        assert db.query(User).count() == 5
        untouched = (
            db.query(User).filter(User.email == "someone.else@example.com").one()
        )
        assert verify_password(existing_password, untouched.password_hash)


def test_four_demo_accounts_login_with_expected_roles_and_sod_workflow(
    demo_env,
) -> None:
    client, testing_session = demo_env
    with testing_session() as db:
        provision_demo_accounts(db, env=PASSWORDS)
        db.commit()

    tokens = {}
    expected_roles = {
        ("admin.demo100@example.com", "DEMO_ADMIN_PASSWORD"): ["admin"],
        ("analyst.demo100@example.com", "DEMO_ANALYST_PASSWORD"): ["analyst"],
        ("operator.demo100@example.com", "DEMO_OPERATOR_PASSWORD"): ["operator"],
        ("campaign.demo100@example.com", "DEMO_CAMPAIGN_MANAGER_PASSWORD"): [
            "campaign_manager"
        ],
    }
    for (email, pw_env), roles in expected_roles.items():
        resp = client.post(
            "/auth/login", json={"email": email, "password": PASSWORDS[pw_env]}
        )
        assert resp.status_code == 200, resp.text
        token = resp.json()["access_token"]
        me = client.get("/auth/me", headers=_auth_headers(token))
        assert me.status_code == 200 and me.json()["roles"] == roles
        tokens[roles[0]] = (token, me.json()["id"])

    analyst_token, analyst_id = tokens["analyst"]
    admin_token, _ = tokens["admin"]

    golden_id = str(uuid4())
    with testing_session() as db:
        db.add(
            GoldenCustomer(
                golden_customer_id=golden_id,
                first_source_batch_id="batch-demo-1",
                anchor_source_id="src-demo-1",
                status="APPROVED",
            )
        )
        db.commit()

    row = {
        "customer_id": golden_id,
        "model_version": "SINTETIS-rbac-demo-1",
        "feature_set_version": "SINTETIS-features-1",
        "label_version": "SINTETIS-labels-1",
        "cutoff_at": datetime.now(timezone.utc).isoformat(),
        "score": 0.88,
        "band": "HIGH",
        "reason_codes": ["PURCHASE_FREQUENCY_90D"],
        "contract_status": "CONTRACT_COMPLIANT",
        "serving_ready": False,
        "approved": False,
        "synthetic_label": "SINTETIS, bukan hasil model",
    }
    canonical = (json.dumps(row, sort_keys=True, allow_nan=False) + "\n").encode()
    manifest = {
        "model_version": "SINTETIS-rbac-demo-1",
        "feature_set_version": "SINTETIS-features-1",
        "label_version": "SINTETIS-labels-1",
        "prediction_type": "CHURN",
        "producer_version": "SINTETIS-producer-1",
        "development_only": True,
        "serving_ready": False,
        "approved": False,
        "prediction_id_produced": False,
        "synthetic_label": "SINTETIS, bukan hasil model",
        "rows": 1,
        "output_sha256": {"records.jsonl": hashlib.sha256(canonical).hexdigest()},
    }
    imported = client.post(
        "/model-predictions/runs/import",
        headers=_auth_headers(analyst_token),
        json={"manifest": manifest, "records": [row]},
    )
    assert imported.status_code == 201, imported.text
    run_id = imported.json()["id"]

    # Submitter cannot review their own run (SoD).
    self_review = client.post(
        f"/model-predictions/runs/{run_id}/review",
        headers=_auth_headers(analyst_token),
        json={"decision": "reviewed", "review_note": "Self-review must fail"},
    )
    assert self_review.status_code == 409

    # Analyst cannot approve usage (admin only).
    forbidden = client.post(
        f"/model-predictions/runs/{run_id}/usage",
        headers=_auth_headers(analyst_token),
        json={"approved": True, "model_author": analyst_id, "note": "Not allowed"},
    )
    assert forbidden.status_code == 403

    # Admin independently reviews the analyst's run, then approves usage.
    reviewed = client.post(
        f"/model-predictions/runs/{run_id}/review",
        headers=_auth_headers(admin_token),
        json={"decision": "reviewed", "review_note": "Independent review passed"},
    )
    assert reviewed.status_code == 200, reviewed.text
    decided = client.post(
        f"/model-predictions/runs/{run_id}/usage",
        headers=_auth_headers(admin_token),
        json={
            "approved": True,
            "model_author": analyst_id,
            "note": "Approved after independent review",
        },
    )
    assert decided.status_code == 200, decided.text
    assert decided.json()["usage_approved"] is True
