"""Regression tests for Schemathesis CI findings and OpenAPI/validation sync."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import api.audit as audit_module
import services.data.ingestion.source_tables  # noqa: F401
from api.database import SQLITE_SCHEMA_TRANSLATE_MAP, Base, get_db
from api.main import app
from api.models import Role, User
from api.security import create_access_token, hash_password
from scripts.seed_schemathesis_ci import seed_schemathesis_fixtures


def _make_seeded_client():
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
        seeded = seed_schemathesis_fixtures(db)
        admin_role = db.query(Role).filter_by(name="admin").one()
        operator_role = db.query(Role).filter_by(name="operator").one()
        admin = User(
            email="st.admin@example.com",
            password_hash=hash_password("ST-Admin-Pass-123!"),
            is_active=True,
        )
        admin.roles.append(admin_role)
        operator = User(
            email="st.operator@example.com",
            password_hash=hash_password("ST-Oper-Pass-123!"),
            is_active=True,
        )
        operator.roles.append(operator_role)
        db.add_all([admin, operator])
        db.commit()
        db.refresh(admin)
        db.refresh(operator)
        headers = {
            "admin": {"Authorization": f"Bearer {create_access_token(admin)}"},
            "operator": {"Authorization": f"Bearer {create_access_token(operator)}"},
        }
    return TestClient(app), factory, seeded, headers


def test_golden_export_openapi_matches_actual_csv_media_type():
    schema = app.openapi()
    export_200 = schema["paths"]["/customers/golden/export"]["get"]["responses"]["200"]
    assert "text/csv" in export_200["content"]
    assert "application/json" not in export_200["content"]

    client, _, seeded, headers = _make_seeded_client()
    try:
        res = client.get("/customers/golden/export", headers=headers["admin"])
        assert res.status_code == 200
        assert res.headers["content-type"].startswith("text/csv")
        assert seeded["golden_customer_id"] in res.text
    finally:
        app.dependency_overrides.clear()


def test_monitoring_drift_rejects_oversized_model_name_and_invalid_values_with_422():
    client, _, _, headers = _make_seeded_client()
    try:
        # Reproduction of Schemathesis OrNOnK: model_name > 64 chars must be 422, not 500.
        too_long = client.post(
            "/monitoring/drift",
            json={
                "model_name": "m" * 65,
                "metric_name": "psi",
                "metric_value": 0.15,
                "threshold": 0.2,
            },
            headers=headers["admin"],
        )
        assert too_long.status_code == 422

        # Negative threshold and NUL bytes must be 422.
        neg_thresh = client.post(
            "/monitoring/drift",
            json={
                "model_name": "churn-v1",
                "metric_name": "psi",
                "metric_value": 0.15,
                "threshold": -0.1,
            },
            headers=headers["admin"],
        )
        assert neg_thresh.status_code == 422

        nul_name = client.post(
            "/monitoring/drift",
            json={
                "model_name": "churn\x00v1",
                "metric_name": "psi",
                "metric_value": 0.15,
                "threshold": 0.2,
            },
            headers=headers["admin"],
        )
        assert nul_name.status_code == 422

        # Valid 64-char model_name returns 201.
        valid = client.post(
            "/monitoring/drift",
            json={
                "model_name": "m" * 64,
                "metric_name": "psi",
                "metric_value": 0.25,
                "threshold": 0.2,
            },
            headers=headers["admin"],
        )
        assert valid.status_code == 201
        assert valid.json()["status"] == "drift"
    finally:
        app.dependency_overrides.clear()


def test_openapi_request_validation_and_seeded_stateful_operations():
    client, factory, seeded, headers = _make_seeded_client()
    try:
        # Idempotency check on seeder
        with factory() as db:
            seeded_again = seed_schemathesis_fixtures(db)
            assert seeded_again["customer_id"] == seeded["customer_id"]

        # Unauthorized check (401)
        assert client.post("/auth/users", json={}).status_code == 401
        # Forbidden role check (403)
        assert (
            client.post(
                "/auth/users",
                json={
                    "email": "new.user@example.com",
                    "password": "Strong-Password-123!",
                    "roles": ["analyst"],
                },
                headers=headers["operator"],
            ).status_code
            == 403
        )
        # Invalid NUL byte in governance notes -> 422
        assert (
            client.post(
                f"/governance/identity-reviews/{seeded['identity_review_id']}/resolve",
                json={"decision": "approved", "review_note": "bad\x00note"},
                headers=headers["admin"],
            ).status_code
            == 422
        )
        assert (
            client.post(
                f"/governance/campaigns/{seeded['campaign_ids']['PendingApproval']}/approval",
                json={"approved": True, "review_comment": "bad\x00comment"},
                headers=headers["admin"],
            ).status_code
            == 422
        )

        # Valid seeded stateful operations succeed (not 404/500)
        assert (
            client.get(
                f"/customers/golden/{seeded['golden_customer_id']}/provenance",
                headers=headers["admin"],
            ).status_code
            == 200
        )
        assert (
            client.post(
                "/decisions/next-best-actions/evaluate",
                json={"customer_id": seeded["customer_id"]},
                headers=headers["admin"],
            ).status_code
            == 201
        )
        assert (
            client.post(
                f"/campaigns/{seeded['campaign_ids']['Draft']}/request-approval",
                headers=headers["admin"],
            ).status_code
            == 200
        )
        assert (
            client.post(
                f"/campaigns/{seeded['campaign_ids']['PendingApproval']}/approve",
                headers=headers["admin"],
            ).status_code
            == 200
        )
        assert (
            client.post(
                f"/campaigns/{seeded['campaign_ids']['Approved']}/launch",
                headers=headers["admin"],
            ).status_code
            == 200
        )
        assert (
            client.post(
                f"/model-predictions/runs/{seeded['prediction_run_id']}/review",
                json={"decision": "reviewed", "review_note": "Independent review ok"},
                headers=headers["admin"],
            ).status_code
            == 200
        )
    finally:
        app.dependency_overrides.clear()


def test_seed_and_ingest_scripts_resolve_api_without_pythonpath():
    """Running scripts directly from repo root must resolve `api` without PYTHONPATH."""
    repo_root = Path(__file__).resolve().parents[2]
    env = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}
    env["DATABASE_URL"] = "sqlite://"
    env["JWT_SECRET"] = "test-only-direct-script-import-secret"

    for script_rel in (
        "scripts/seed_schemathesis_ci.py",
        "scripts/ingest_crm_csv_100.py",
    ):
        probe = (
            "import importlib.util, sys; "
            f"sys.path[0] = {str(repo_root / 'scripts')!r}; "
            f"spec = importlib.util.spec_from_file_location('probe', {str(repo_root / script_rel)!r}); "
            "mod = importlib.util.module_from_spec(spec); "
            "sys.modules['probe'] = mod; "
            "spec.loader.exec_module(mod); "
            "assert hasattr(mod, 'main')"
        )
        res = subprocess.run(
            [sys.executable, "-c", probe],
            cwd=str(repo_root),
            env=env,
            capture_output=True,
            text=True,
        )
        assert (
            res.returncode == 0
        ), f"{script_rel} failed without PYTHONPATH:\n{res.stderr}"

    # Also invoke scripts/ingest_crm_csv_100.py --help directly as a script
    direct = subprocess.run(
        [sys.executable, "scripts/ingest_crm_csv_100.py", "--help"],
        cwd=str(repo_root),
        env=env,
        capture_output=True,
        text=True,
    )
    assert direct.returncode == 0, direct.stderr
