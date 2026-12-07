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


def test_provision_demo_accounts_is_idempotent_and_preserves_existing(
    demo_env,
) -> None:
    _, testing_session = demo_env
    existing_admin_password = "ExistingAdminPassword#2026"

    with testing_session() as db:
        admin_role = db.query(Role).filter(Role.name == "admin").one()
        existing_admin = User(
            email="decider.demo@example.com",
            password_hash=hash_password(existing_admin_password),
            roles=[admin_role],
        )
        db.add(existing_admin)
        db.commit()
        original_hash = existing_admin.password_hash

        env = {
            "DEMO_AUTHOR_PASSWORD": "AuthorDemoPassword#2026",
            "DEMO_REVIEWER_PASSWORD": "ReviewerDemoPassword#2026",
            "DEMO_ADMIN_PASSWORD": "DifferentNewPassword#2026",
            "DEMO_OPERATOR_PASSWORD": "OperatorDemoPassword#2026",
            "DEMO_CAMPAIGN_MANAGER_PASSWORD": "CampaignDemoPassword#2026",
        }

        first_run = provision_demo_accounts(db, env=env)
        db.commit()
        assert [item["status"] for item in first_run] == [
            "created",
            "created",
            "exists_skipped",
            "created",
            "created",
        ]

        refreshed_admin = (
            db.query(User).filter(User.email == "decider.demo@example.com").one()
        )
        assert refreshed_admin.password_hash == original_hash
        assert verify_password(existing_admin_password, refreshed_admin.password_hash)

        second_run = provision_demo_accounts(db, env=env)
        assert [item["status"] for item in second_run] == ["exists_skipped"] * 5
        assert db.query(User).count() == 5


def test_three_demo_accounts_rbac_and_author_reviewer_decider_workflow(
    demo_env,
) -> None:
    client, testing_session = demo_env

    author_pw = "AuthorDemoPassword#2026"
    reviewer_pw = "ReviewerDemoPassword#2026"
    decider_pw = "DeciderDemoPassword#2026"

    golden_id = str(uuid4())
    with testing_session() as db:
        provision_demo_accounts(
            db,
            env={
                "DEMO_AUTHOR_PASSWORD": author_pw,
                "DEMO_REVIEWER_PASSWORD": reviewer_pw,
                "DEMO_ADMIN_PASSWORD": decider_pw,
                "DEMO_OPERATOR_PASSWORD": "OperatorDemoPassword#2026",
                "DEMO_CAMPAIGN_MANAGER_PASSWORD": "CampaignDemoPassword#2026",
            },
        )
        db.add(
            GoldenCustomer(
                golden_customer_id=golden_id,
                first_source_batch_id="batch-demo-1",
                anchor_source_id="src-demo-1",
                status="APPROVED",
            )
        )
        db.commit()

    author_token = _login(client, "moses.author.demo@example.com", author_pw)
    reviewer_token = _login(client, "moses.reviewer.demo@example.com", reviewer_pw)
    decider_token = _login(client, "decider.demo@example.com", decider_pw)

    author_me = client.get("/auth/me", headers=_auth_headers(author_token))
    reviewer_me = client.get("/auth/me", headers=_auth_headers(reviewer_token))
    decider_me = client.get("/auth/me", headers=_auth_headers(decider_token))
    assert author_me.status_code == 200 and author_me.json()["roles"] == ["analyst"]
    assert reviewer_me.status_code == 200 and reviewer_me.json()["roles"] == ["analyst"]
    assert decider_me.status_code == 200 and decider_me.json()["roles"] == ["admin"]

    # Unauthorized action check: analyst cannot create users (requires admin)
    forbidden_create = client.post(
        "/auth/users",
        headers=_auth_headers(author_token),
        json={
            "email": "unauthorized@example.com",
            "password": "StrongPassword#2026",
            "roles": ["analyst"],
        },
    )
    assert forbidden_create.status_code == 403

    # 1. Author imports a prediction run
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
        headers=_auth_headers(author_token),
        json={"manifest": manifest, "records": [row]},
    )
    assert imported.status_code == 201, imported.text
    run_id = imported.json()["id"]

    # D1 guard: Author cannot review their own submitted run
    self_review = client.post(
        f"/model-predictions/runs/{run_id}/review",
        headers=_auth_headers(author_token),
        json={"decision": "reviewed", "review_note": "Self-review must fail"},
    )
    assert self_review.status_code == 409

    # RBAC guard: Reviewer (analyst) cannot approve production usage (requires admin)
    forbidden_usage = client.post(
        f"/model-predictions/runs/{run_id}/usage",
        headers=_auth_headers(reviewer_token),
        json={
            "approved": True,
            "model_author": author_me.json()["id"],
            "note": "Analyst cannot approve usage",
        },
    )
    assert forbidden_usage.status_code == 403

    # 2. Reviewer independently reviews the Author's run
    reviewed = client.post(
        f"/model-predictions/runs/{run_id}/review",
        headers=_auth_headers(reviewer_token),
        json={"decision": "reviewed", "review_note": "Independent review passed"},
    )
    assert reviewed.status_code == 200, reviewed.text
    assert reviewed.json()["review_status"] == "reviewed"

    # 3. Decider/Admin approves usage with Author recorded as model_author
    decided = client.post(
        f"/model-predictions/runs/{run_id}/usage",
        headers=_auth_headers(decider_token),
        json={
            "approved": True,
            "model_author": author_me.json()["id"],
            "note": "Approved after independent review",
        },
    )
    assert decided.status_code == 200, decided.text
    assert decided.json()["usage_approved"] is True
