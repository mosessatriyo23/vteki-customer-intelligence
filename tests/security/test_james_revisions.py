from __future__ import annotations

import json
import logging
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import api.auth as auth_module
import api.model_predictions as mp_module
import worker.prediction_import as wpi_module
import worker.scheduler as scheduler_module
from api.database import Base, get_db
from api.main import app
from api.models import (
    AuditEvent,
    BatchJob,
    Customer,
    GoldenCustomer,
    ModelPredictionRun,
    PipelineRun,
    Role,
    User,
)
from api.security import hash_password
from services.data.models.prediction_review import (
    ImportSizeLimitError,
    validate_prediction_import,
)
from worker.runner import process_one


def _inline_executor(handler, payload, timeout_seconds, cancellation_requested):
    return handler(payload)


@pytest.fixture()
def test_env(monkeypatch):
    schema_map = {t.schema: None for t in Base.metadata.tables.values() if t.schema}
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
        execution_options={"schema_translate_map": schema_map},
    )
    Base.metadata.create_all(bind=engine)
    factory = sessionmaker(autocommit=False, autoflush=False, bind=engine)

    with factory() as db:
        admin_role = Role(name="admin")
        analyst_role = Role(name="analyst")
        operator_role = Role(name="operator")
        db.add_all([admin_role, analyst_role, operator_role])
        db.flush()

        admin = User(
            email="admin.rev@example.com",
            password_hash=hash_password("AdminRevPass123!"),
            roles=[admin_role],
        )
        analyst = User(
            email="analyst.rev@example.com",
            password_hash=hash_password("AnalystRevPass123!"),
            roles=[analyst_role],
        )
        db.add_all([admin, analyst])
        db.commit()

    def override_get_db():
        db = factory()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    old_audit_factory = getattr(app.state, "audit_session_factory", None)
    app.state.audit_session_factory = factory
    monkeypatch.setenv("JWT_SECRET", "james-revision-test-jwt-secret-0123456789")
    monkeypatch.setattr(wpi_module, "SessionLocal", factory)
    monkeypatch.setattr(scheduler_module, "SessionLocal", factory)
    auth_module.login_rate_limiter.reset()

    with TestClient(app) as client:
        yield client, factory

    app.dependency_overrides.clear()
    app.state.audit_session_factory = old_audit_factory
    auth_module.login_rate_limiter.reset()
    engine.dispose()


def _login(client: TestClient, email: str, password: str) -> str:
    resp = client.post("/auth/login", json={"email": email, "password": password})
    assert resp.status_code == 200, resp.text
    return resp.json()["access_token"]


def _valid_manifest_and_record(golden_id: str) -> tuple[dict, list[dict]]:
    import hashlib

    record = {
        "customer_id": golden_id,
        "cutoff_at": "2026-12-01T00:00:00+00:00",
        "model_version": "rev-model-v1",
        "feature_set_version": "rev-fs-v1",
        "label_version": "rev-lbl-v1",
        "score": 0.42,
        "band": "medium",
        "contract_status": "SCHEMA_PARTIAL",
        "serving_ready": False,
        "approved": False,
        "reason_codes": ["R1"],
    }
    canonical_line = json.dumps(record, sort_keys=True, allow_nan=False) + "\n"
    manifest = {
        "development_only": True,
        "serving_ready": False,
        "approved": False,
        "prediction_id_produced": False,
        "model_version": "rev-model-v1",
        "feature_set_version": "rev-fs-v1",
        "label_version": "rev-lbl-v1",
        "prediction_type": "churn_risk",
        "producer_version": "rev-prod-1",
        "rows": 1,
        "output_sha256": {
            "records.jsonl": hashlib.sha256(canonical_line.encode("utf-8")).hexdigest()
        },
    }
    return manifest, [record]


def test_task_a_request_id_and_correlation_id_separated_across_api_and_worker(
    test_env, tmp_path: Path, monkeypatch
):
    client, factory = test_env
    token = _login(client, "admin.rev@example.com", "AdminRevPass123!")

    golden_id = "11111111-1111-4111-8111-111111111111"
    with factory() as db:
        db.add(
            GoldenCustomer(
                golden_customer_id=golden_id,
                first_source_batch_id="batch-test-1",
                anchor_source_id="src-1",
                status="APPROVED",
            )
        )
        db.commit()

    manifest, records = _valid_manifest_and_record(golden_id)
    artifact_dir = tmp_path / "run_corr_check"
    artifact_dir.mkdir()
    (artifact_dir / "contract_manifest.json").write_text(
        json.dumps(manifest), encoding="utf-8"
    )
    (artifact_dir / "records.jsonl").write_text(
        "\n".join(json.dumps(r) for r in records), encoding="utf-8"
    )
    monkeypatch.setenv("PREDICTION_IMPORT_ROOT", str(tmp_path))

    # 80-character correlation_id (> 64-char request_id column limit)
    long_corr = "corr-trace-" + "a" * 69
    resp = client.post(
        "/model-predictions/runs/import-jobs",
        json={"artifact_dir": "run_corr_check"},
        headers={
            "Authorization": f"Bearer {token}",
            "X-Correlation-ID": long_corr,
        },
    )
    assert resp.status_code == 202, resp.text
    req_id = resp.headers["X-Request-ID"]
    assert resp.headers["X-Correlation-ID"] == long_corr
    assert req_id != long_corr
    assert len(req_id) <= 64
    assert resp.json()["payload"]["correlation_id"] == long_corr

    # Execute worker and verify correlation_id persisted through completion
    assert process_one(factory, handler_executor=_inline_executor)

    with factory() as db:
        events = db.scalars(
            select(AuditEvent).where(AuditEvent.correlation_id == long_corr)
        ).all()
        event_types = {e.event_type for e in events}
        assert "model.prediction_import.queued" in event_types
        assert "batch.started" in event_types
        assert "model.prediction_run.imported_for_review" in event_types
        assert "batch.completed" in event_types
        for ev in events:
            assert ev.request_id != long_corr
            assert len(ev.request_id) <= 64


def test_task_c_worker_error_code_diagnostic_id_and_safe_logging(test_env, caplog):
    _, factory = test_env

    def secret_failing_handler(_payload: dict) -> dict:
        raise RuntimeError(
            "Internal DB crash password=SuperSecret123! token=eyJhbGciOiJIUzI1NiJ9"
        )

    with factory() as db:
        job = BatchJob(
            kind="secret_boom",
            payload={"correlation_id": "corr-diag-check-01"},
            max_attempts=1,
        )
        db.add(job)
        db.commit()
        job_id = job.id

    with caplog.at_level(logging.ERROR, logger="worker.runner"):
        assert process_one(
            factory,
            handlers={"secret_boom": secret_failing_handler},
            handler_executor=_inline_executor,
        )

    with factory() as db:
        job = db.get(BatchJob, job_id)
        assert job is not None
        assert job.status == "failed"
        assert job.last_error is not None
        assert job.last_error.startswith("WORKER_JOB_FAILED (diagnostic_id=diag-")
        assert "SuperSecret123!" not in job.last_error
        assert "Internal DB crash" not in job.last_error
        assert "corr-diag-check-01" not in job.last_error

        audit = db.scalar(
            select(AuditEvent).where(
                AuditEvent.correlation_id == "corr-diag-check-01",
                AuditEvent.event_type == "batch.failed",
            )
        )
        assert audit is not None
        assert audit.details["error_code"] == "WORKER_JOB_FAILED"
        diag_id = audit.details["diagnostic_id"]
        assert diag_id.startswith("diag-")
        assert diag_id != audit.correlation_id
        assert "SuperSecret123!" not in json.dumps(audit.details)

    combined_logs = "\n".join(r.getMessage() for r in caplog.records)
    assert diag_id in combined_logs
    assert "WORKER_JOB_FAILED" in combined_logs
    assert "SuperSecret123!" not in combined_logs
    assert "eyJhbGciOiJIUzI1NiJ9" not in combined_logs
    assert "[REDACTED]" in combined_logs


def test_task_d_customer_search_wildcards_pagination_and_validation(test_env):
    client, factory = test_env
    token = _login(client, "admin.rev@example.com", "AdminRevPass123!")

    with factory() as db:
        db.add_all(
            [
                Customer(
                    customer_code="CUST_PCT",
                    full_name="100% Real Customer",
                    email="pct@example.com",
                    segment="VIP",
                    is_demo=False,
                ),
                Customer(
                    customer_code="CUST_NORM",
                    full_name="Normal Customer",
                    email="norm@example.com",
                    segment="GROWTH",
                    is_demo=False,
                ),
                Customer(
                    customer_code="CUST_DEMO",
                    full_name="100% Hidden Demo",
                    email="demo@example.com",
                    segment="VIP",
                    is_demo=True,
                ),
            ]
        )
        db.commit()

    headers = {"Authorization": f"Bearer {token}"}

    # Literal '%' must not match every row as a SQL wildcard
    r_pct = client.get("/customers", params={"q": "100%"}, headers=headers)
    assert r_pct.status_code == 200
    assert [c["customer_code"] for c in r_pct.json()] == ["CUST_PCT"]

    # Whitespace-only q/segment returns all non-demo customers
    r_empty = client.get(
        "/customers", params={"q": "   ", "segment": "   "}, headers=headers
    )
    assert r_empty.status_code == 200
    assert len(r_empty.json()) == 2
    assert all(c["customer_code"] != "CUST_DEMO" for c in r_empty.json())

    # Pagination
    r_p1 = client.get("/customers", params={"limit": 1, "offset": 0}, headers=headers)
    r_p2 = client.get("/customers", params={"limit": 1, "offset": 1}, headers=headers)
    assert len(r_p1.json()) == 1 and len(r_p2.json()) == 1
    assert r_p1.json()[0]["id"] != r_p2.json()[0]["id"]

    # Invalid input (> 128 chars or negative offset)
    assert (
        client.get("/customers", params={"q": "a" * 129}, headers=headers).status_code
        == 422
    )
    assert (
        client.get("/customers", params={"offset": -1}, headers=headers).status_code
        == 422
    )
    assert client.get("/customers").status_code == 401


def test_task_d_import_size_limits_consistent_across_api_validator_worker(
    test_env, tmp_path: Path, monkeypatch
):
    client, factory = test_env
    token = _login(client, "admin.rev@example.com", "AdminRevPass123!")
    golden_id = "22222222-2222-4222-8222-222222222222"
    manifest, records = _valid_manifest_and_record(golden_id)

    # Pure validator rejects oversized manifest & records
    with pytest.raises(ImportSizeLimitError) as exc_info:
        validate_prediction_import(manifest, records, max_manifest_bytes=10)
    assert exc_info.value.error_code == "IMPORT_PAYLOAD_TOO_LARGE"

    # API returns 413 with stable error code when limit exceeded
    monkeypatch.setattr(mp_module, "PREDICTION_IMPORT_MAX_HTTP_BYTES", 50)
    resp = client.post(
        "/model-predictions/runs/import",
        json={"manifest": manifest, "records": records},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 413
    assert resp.json()["detail"]["code"] == "IMPORT_PAYLOAD_TOO_LARGE"

    # Worker rejects oversized artifact with IMPORT_PAYLOAD_TOO_LARGE
    artifact_dir = tmp_path / "oversized_run"
    artifact_dir.mkdir()
    (artifact_dir / "contract_manifest.json").write_text(
        json.dumps(manifest), encoding="utf-8"
    )
    (artifact_dir / "records.jsonl").write_text(
        json.dumps(records[0]) + "\n", encoding="utf-8"
    )
    monkeypatch.setenv("PREDICTION_IMPORT_ROOT", str(tmp_path))
    monkeypatch.setattr(wpi_module, "MAX_ARTIFACT_BYTES", 50)

    q_resp = client.post(
        "/model-predictions/runs/import-jobs",
        json={"artifact_dir": "oversized_run"},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert q_resp.status_code == 202
    assert process_one(factory, handler_executor=_inline_executor)

    with factory() as db:
        job = db.get(BatchJob, q_resp.json()["id"])
        assert job is not None
        assert job.status == "failed"
        assert "IMPORT_PAYLOAD_TOO_LARGE" in (job.last_error or "")


def test_task_d_worker_restart_recovery_and_idempotent_retry(
    test_env, tmp_path: Path, monkeypatch
):
    client, factory = test_env
    token = _login(client, "admin.rev@example.com", "AdminRevPass123!")

    # Orphaned PipelineRun recovery after worker crash/restart
    with factory() as db:
        db.add(
            PipelineRun(
                id="orphan-run-1",
                status="running",
                started_at=datetime.now(timezone.utc) - timedelta(hours=2),
            )
        )
        db.commit()

    assert scheduler_module.recover_orphaned_pipeline_runs(max_age_seconds=60) == 1
    with factory() as db:
        orphan = db.get(PipelineRun, "orphan-run-1")
        assert orphan is not None
        assert orphan.status == "failed"
        assert orphan.error_summary == "PIPELINE_ORPHANED_AFTER_WORKER_RESTART"

    # Idempotent import retry: running same artifact twice produces 1 run & 1 audit event
    golden_id = "33333333-3333-4333-8333-333333333333"
    with factory() as db:
        db.add(
            GoldenCustomer(
                golden_customer_id=golden_id,
                first_source_batch_id="batch-test-1",
                anchor_source_id="src-1",
                status="APPROVED",
            )
        )
        db.commit()

    manifest, records = _valid_manifest_and_record(golden_id)
    artifact_dir = tmp_path / "retry_run"
    artifact_dir.mkdir()
    (artifact_dir / "contract_manifest.json").write_text(
        json.dumps(manifest), encoding="utf-8"
    )
    (artifact_dir / "records.jsonl").write_text(
        json.dumps(records[0]) + "\n", encoding="utf-8"
    )
    monkeypatch.setenv("PREDICTION_IMPORT_ROOT", str(tmp_path))

    for _ in range(2):
        r = client.post(
            "/model-predictions/runs/import-jobs",
            json={"artifact_dir": "retry_run"},
            headers={"Authorization": f"Bearer {token}"},
        )
        assert r.status_code == 202
        assert process_one(factory, handler_executor=_inline_executor)

    with factory() as db:
        runs = db.scalars(select(ModelPredictionRun)).all()
        assert len(runs) == 1
        audits = db.scalars(
            select(AuditEvent).where(
                AuditEvent.event_type == "model.prediction_run.imported_for_review"
            )
        ).all()
        assert len(audits) == 1


def test_task_e_login_rate_limiting_recovery_and_no_enumeration(test_env, monkeypatch):
    client, _ = test_env
    limiter = auth_module.LoginRateLimiter(
        max_attempts=3, window_seconds=5, lockout_seconds=1, ip_multiplier=10
    )
    monkeypatch.setattr(auth_module, "login_rate_limiter", limiter)

    # 3 failed attempts for non-existent user -> 401, then 4th -> 429
    for _ in range(3):
        r = client.post(
            "/auth/login",
            json={"email": "nobody@example.com", "password": "WrongPassword!"},
        )
        assert r.status_code == 401
        assert r.json()["detail"] == "Invalid email or password"

    r_limited = client.post(
        "/auth/login",
        json={"email": "nobody@example.com", "password": "WrongPassword!"},
    )
    assert r_limited.status_code == 429
    assert "Retry-After" in r_limited.headers
    assert (
        r_limited.json()["detail"] == "Too many login attempts. Please try again later."
    )

    # Same generic 429 response for existing user (no email enumeration)
    for _ in range(3):
        r = client.post(
            "/auth/login",
            json={"email": "admin.rev@example.com", "password": "WrongPassword!"},
        )
        assert r.status_code == 401
    r_limited_existing = client.post(
        "/auth/login",
        json={"email": "admin.rev@example.com", "password": "AdminRevPass123!"},
    )
    assert r_limited_existing.status_code == 429
    assert r_limited_existing.json()["detail"] == r_limited.json()["detail"]

    # Temporary lockout recovers after lockout_seconds (never permanent lockout)
    time.sleep(1.05)
    r_ok = client.post(
        "/auth/login",
        json={"email": "admin.rev@example.com", "password": "AdminRevPass123!"},
    )
    assert r_ok.status_code == 200
    assert "access_token" in r_ok.json()


def test_task_e_audit_user_creation_and_unauthorized_rejection(test_env):
    client, factory = test_env
    admin_token = _login(client, "admin.rev@example.com", "AdminRevPass123!")
    analyst_token = _login(client, "analyst.rev@example.com", "AnalystRevPass123!")

    # Non-admin cannot create user
    r_forbid = client.post(
        "/auth/users",
        json={
            "email": "unauthorized.new@example.com",
            "password": "VerySecretNewUser123!",
            "roles": ["analyst"],
        },
        headers={"Authorization": f"Bearer {analyst_token}"},
    )
    assert r_forbid.status_code == 403

    # Admin creates user -> append-only audit event created with safe metadata only
    corr_id = "corr-user-create-01"
    r_create = client.post(
        "/auth/users",
        json={
            "email": "audited.new@example.com",
            "password": "VerySecretNewUser123!",
            "roles": ["analyst"],
        },
        headers={
            "Authorization": f"Bearer {admin_token}",
            "X-Correlation-ID": corr_id,
        },
    )
    assert r_create.status_code == 201, r_create.text
    created_id = r_create.json()["id"]
    req_id = r_create.headers["X-Request-ID"]

    with factory() as db:
        audit = db.scalar(
            select(AuditEvent).where(
                AuditEvent.event_type == "user.created",
                AuditEvent.correlation_id == corr_id,
            )
        )
        assert audit is not None
        assert audit.request_id == req_id
        assert audit.request_id != corr_id
        assert audit.entity_type == "user"
        assert audit.entity_id == str(created_id)
        assert audit.actor_id is not None
        assert audit.occurred_at is not None
        assert audit.details["target_user_id"] == created_id
        assert audit.details["email"] == "audited.new@example.com"
        assert audit.details["roles"] == ["analyst"]
        serialized = json.dumps(audit.details)
        assert "VerySecretNewUser123!" not in serialized
        assert "password" not in serialized.lower()
