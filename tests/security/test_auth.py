import os
import re

os.environ["JWT_SECRET"] = "test-only-secret-that-is-long-enough-for-hmac"
os.environ["DATABASE_URL"] = "sqlite://"

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from api.database import SQLITE_SCHEMA_TRANSLATE_MAP, Base, get_db
from api.main import app
from api.models import (
    AuditEvent,
    BatchJob,
    Campaign,
    CampaignMeasurement,
    Customer,
    DecisionTrace,
    GoldenCustomer,
    HumanOverride,
    NBADecision,
    RegistryVersion,
    Role,
    SourceIdentityMapping,
    User,
)
from api.security import hash_password, verify_password
from worker import tasks as worker_tasks
from worker.runner import process_one


def inline_executor(handler, payload, timeout_seconds, cancellation_requested):
    """Run the handler in-process for the SQLite TestClient database."""
    return handler(payload)


@pytest.fixture
def client():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    ).execution_options(schema_translate_map=SQLITE_SCHEMA_TRANSLATE_MAP)
    TestingSession = sessionmaker(bind=engine, expire_on_commit=False)
    Base.metadata.create_all(engine)
    with TestingSession() as db:
        admin = Role(name="admin")
        analyst = Role(name="analyst")
        campaign_manager = Role(name="campaign_manager")
        db.add_all([admin, analyst, campaign_manager])
        db.flush()
        db.add_all(
            [
                User(
                    email="admin@example.com",
                    password_hash=hash_password("correct-horse-battery"),
                    roles=[admin],
                ),
                User(
                    email="analyst@example.com",
                    password_hash=hash_password("correct-horse-battery"),
                    roles=[analyst],
                ),
                User(
                    email="campaign@example.com",
                    password_hash=hash_password("correct-horse-battery"),
                    roles=[campaign_manager],
                ),
            ]
        )
        db.commit()

    def override_get_db():
        with TestingSession() as db:
            yield db

    app.dependency_overrides[get_db] = override_get_db
    app.state.audit_session_factory = TestingSession
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()
    del app.state.audit_session_factory
    Base.metadata.drop_all(engine)
    engine.dispose()


def token_for(client: TestClient, email: str) -> str:
    response = client.post(
        "/auth/login",
        json={"email": email, "password": "correct-horse-battery"},
    )
    assert response.status_code == 200
    return response.json()["access_token"]


def seed_proposed_decision(
    customer_id: int,
    *,
    correlation_id: str,
    recommended_action: str,
    rationale: dict,
) -> int:
    """Create a legacy proposed row for override/linking regression coverage."""
    with app.state.audit_session_factory() as db:
        decision = NBADecision(
            customer_id=customer_id,
            correlation_id=correlation_id,
            recommended_action=recommended_action,
            rationale=rationale,
            status="proposed",
        )
        db.add(decision)
        db.flush()
        db.add(
            DecisionTrace(
                correlation_id=correlation_id,
                customer_code=f"TEST-{customer_id}",
                trigger_event="nba.recommended",
                decision_output=recommended_action,
                step_logs=[{"decision_id": decision.id, "rationale": rationale}],
            )
        )
        db.commit()
        return decision.id


def link_approved_golden_identity(customer_id: int, customer_code: str) -> None:
    golden_id = f"golden-{customer_code.lower()}"
    with app.state.audit_session_factory.begin() as db:
        db.add(RegistryVersion(version_tag="test-registry-v1", algorithm="exact"))
        db.add(
            GoldenCustomer(
                golden_customer_id=golden_id,
                first_source_batch_id="test-batch",
                anchor_source_id=customer_code,
                status="APPROVED",
            )
        )
        db.flush()
        customer = db.get(Customer, customer_id)
        assert customer is not None
        customer.golden_customer_id = golden_id
        db.add(
            SourceIdentityMapping(
                source_customer_id=customer_code,
                golden_customer_id=golden_id,
                registry_version="test-registry-v1",
                source_batch_id="test-batch",
                assignment_type="EXACT",
            )
        )


def test_auth_openapi_declares_runtime_email_domain_restriction():
    from api.validation import EMAIL_SCHEMA_PATTERN

    schemas = app.openapi()["components"]["schemas"]
    user_schema = schemas["UserCreate"]
    user_email = user_schema["properties"]["email"]
    customer_email = schemas["CustomerCreate"]["properties"]["email"]
    assert user_email["format"] == "email"
    assert user_email["pattern"] == EMAIL_SCHEMA_PATTERN
    assert customer_email["format"] == "email"
    assert customer_email["pattern"] == EMAIL_SCHEMA_PATTERN
    assert "additionalProperties" not in user_schema  # extras intentionally ignored


def test_login_and_current_user(client: TestClient):
    token = token_for(client, "analyst@example.com")
    response = client.get("/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 200
    assert response.json()["roles"] == ["analyst"]


def test_api_extra_user_fields_are_ignored(client: TestClient):
    token = token_for(client, "admin@example.com")
    response = client.post(
        "/auth/users",
        headers={"Authorization": f"Bearer {token}"},
        json={
            "email": "extra-ignored@example.com",
            "password": "correct-horse-battery",
            "roles": ["analyst"],
            "unknown": 7,
            "": None,
        },
    )
    assert response.status_code == 201
    assert response.json()["email"] == "extra-ignored@example.com"
    assert set(response.json()) == {"id", "email", "roles"}


def test_api_reserved_email_domain_returns_422(client: TestClient):
    token = token_for(client, "admin@example.com")
    assert (
        client.post(
            "/auth/users",
            headers={"Authorization": f"Bearer {token}"},
            json={
                "email": "reserved@example.test",
                "password": "correct-horse-battery",
                "roles": ["analyst"],
            },
        ).status_code
        == 422
    )
    with TestClient(app) as other:
        assert (
            other.post(
                "/auth/login",
                json={"email": "reserved@example.test", "password": "any"},
            ).status_code
            == 422
        )


def test_rbac_rejects_analyst_and_allows_admin(client: TestClient):
    analyst_token = token_for(client, "analyst@example.com")
    admin_token = token_for(client, "admin@example.com")
    assert (
        client.get(
            "/admin/health", headers={"Authorization": f"Bearer {analyst_token}"}
        ).status_code
        == 403
    )
    assert (
        client.get(
            "/admin/health", headers={"Authorization": f"Bearer {admin_token}"}
        ).status_code
        == 200
    )


def test_nba_evaluation_is_persisted_fail_closed_and_not_campaign_eligible(
    client: TestClient,
):
    admin_token = token_for(client, "admin@example.com")
    analyst_token = token_for(client, "analyst@example.com")
    campaign_token = token_for(client, "campaign@example.com")
    admin_headers = {"Authorization": f"Bearer {admin_token}"}
    analyst_headers = {"Authorization": f"Bearer {analyst_token}"}
    campaign_headers = {"Authorization": f"Bearer {campaign_token}"}

    legacy_manual = client.post(
        "/decisions/next-best-actions",
        headers=admin_headers,
        json={"customer_id": 1, "recommended_action": "Aksi contoh"},
    )
    assert legacy_manual.status_code == 405

    registered = client.post(
        "/customers",
        headers=admin_headers,
        json={
            "customer_code": "NBA-REAL-001",
            "full_name": "Pelanggan Terdaftar",
            "email": "nba-customer@example.com",
            "segment": "Terdaftar",
        },
    )
    assert registered.status_code == 201, registered.text
    customer_id = registered.json()["id"]

    unmapped = client.post(
        "/decisions/next-best-actions/evaluate",
        headers=analyst_headers,
        json={"customer_id": customer_id},
    )
    assert unmapped.status_code == 409
    link_approved_golden_identity(customer_id, "NBA-REAL-001")

    boolean_id = client.post(
        "/decisions/next-best-actions/evaluate",
        headers=analyst_headers,
        json={"customer_id": True},
    )
    assert boolean_id.status_code == 422

    integral_float_id = client.post(
        "/decisions/next-best-actions/evaluate",
        headers=analyst_headers,
        json={"customer_id": float(customer_id)},
    )
    assert integral_float_id.status_code == 201, integral_float_id.text

    denied = client.post(
        "/decisions/next-best-actions/evaluate",
        headers=campaign_headers,
        json={"customer_id": customer_id},
    )
    assert denied.status_code == 403

    evaluated = client.post(
        "/decisions/next-best-actions/evaluate",
        headers=analyst_headers,
        json={"customer_id": customer_id},
    )
    assert evaluated.status_code == 201, evaluated.text
    result = evaluated.json()
    assert result["selected_action"] == "NO_ACTION"
    assert result["status"] == "accepted"
    assert result["engine_version"]
    assert result["degraded_input"] is True
    assert result["serving_ready"] is False

    decisions = client.get("/governance/nba-decisions", headers=analyst_headers).json()
    persisted = next(item for item in decisions if item["id"] == result["id"])
    assert persisted["customer_code"] == "NBA-REAL-001"
    assert persisted["rationale"]["serving_ready"] is False

    blocked_campaign = client.post(
        "/campaigns",
        headers=campaign_headers,
        json={
            "name": "Campaign tanpa tindakan",
            "target_segment": "Terdaftar",
            "channel": "email_sim",
            "nba_decision_id": result["id"],
        },
    )
    assert blocked_campaign.status_code == 409
    trace = client.get(
        f"/audit/decision-trace/{evaluated.headers['x-correlation-id']}",
        headers=analyst_headers,
    )
    assert trace.status_code == 200
    assert trace.json()["decision_steps"]


def test_login_rejects_invalid_password(client: TestClient):
    response = client.post(
        "/auth/login",
        json={"email": "admin@example.com", "password": "not-the-password"},
    )
    assert response.status_code == 401


def test_bcrypt_hash_verifies_long_password_without_truncation():
    password = "correct horse battery " * 5
    encoded = hash_password(password)
    assert encoded.startswith("$2b$")
    assert verify_password(password, encoded)
    assert not verify_password(password + "!", encoded)


def test_user_creation_email_schema_rejects_reserved_domains(client: TestClient):
    schema = client.get("/openapi.json").json()
    user_email = schema["components"]["schemas"]["UserCreate"]["properties"]["email"]
    assert user_email["format"] == "email"
    pattern = user_email["pattern"]
    invalid_emails = (
        "0@0.0",  # Schemathesis CI regression: numeric TLD
        "other@0.123",
        "a@b.c0",
        "user@g.test",
        "user@example.invalid",
        "user@corp.local",
        "user@x.ONION",
        "user@a.ARPA",
        "user@-invalid.com",
        "user@invalid-.com",
        "user@example..com",
        "user..name@example.com",
    )
    for email in invalid_emails:
        assert re.fullmatch(pattern, email) is None, email
    for email in (
        "person@example.com",
        "new.user+tag@example.co.id",
        "0@0.aa",  # numeric domain labels are fine if the TLD is valid
    ):
        assert re.fullmatch(pattern, email) is not None, email

    token = token_for(client, "admin@example.com")
    headers = {"Authorization": f"Bearer {token}"}
    invalid = client.post(
        "/auth/users",
        json={
            "email": "user@g.test",
            "password": "long-enough-password",
            "roles": ["analyst"],
        },
        headers=headers,
    )
    assert invalid.status_code == 422
    numeric_tld = client.post(
        "/auth/users",
        json={
            "email": "0@0.0",
            "password": "long-enough-password",
            "roles": ["analyst"],
        },
        headers=headers,
    )
    assert numeric_tld.status_code == 422
    valid = client.post(
        "/auth/users",
        json={
            "email": "new.user@example.com",
            "password": "long-enough-password",
            "roles": ["analyst"],
        },
        headers=headers,
    )
    assert valid.status_code == 201, valid.text


def test_openapi_documents_authentication_and_authorization_errors():
    schema = app.openapi()
    assert "401" in schema["paths"]["/auth/me"]["get"]["responses"]
    assert "403" in schema["paths"]["/admin/health"]["get"]["responses"]


def test_audit_records_authenticated_actor(client: TestClient):
    token = token_for(client, "analyst@example.com")
    correlation_id = "customer-journey-42"
    response = client.get(
        "/auth/me",
        headers={
            "Authorization": f"Bearer {token}",
            "X-Correlation-ID": correlation_id,
        },
    )
    assert response.status_code == 200
    assert response.headers["x-correlation-id"] == correlation_id
    with app.state.audit_session_factory() as db:
        event = (
            db.query(AuditEvent)
            .filter(AuditEvent.path == "/auth/me")
            .order_by(AuditEvent.id.desc())
            .first()
        )
        assert event is not None
        assert event.actor_id == 2
        assert event.status_code == 200
        assert event.correlation_id == correlation_id
    trace = client.get(
        f"/audit/trace/{correlation_id}",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert trace.status_code == 200
    trace_payload = trace.json()
    assert trace_payload["correlation_id"] == correlation_id
    assert any(event["path"] == "/auth/me" for event in trace_payload["audit_events"])
    assert trace_payload["audit_events_returned"] >= 1
    assert trace_payload["audit_events_truncated"] is False


def test_customer_seed_is_disabled_and_registered_customer_search_requires_authentication(
    client: TestClient,
):
    admin_token = token_for(client, "admin@example.com")
    seed = client.post(
        "/customers/seed", headers={"Authorization": f"Bearer {admin_token}"}
    )
    assert seed.status_code == 410
    created = client.post(
        "/customers",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={
            "customer_code": "REAL-1001",
            "full_name": "Budi Santoso",
            "email": "budi@example.com",
            "segment": "Premium",
        },
    )
    assert created.status_code == 201
    assert created.json()["ltv"] is None
    assert created.json()["churn_risk"] is None
    analyst_token = token_for(client, "analyst@example.com")
    response = client.get(
        "/customers?q=Budi", headers={"Authorization": f"Bearer {analyst_token}"}
    )
    assert response.status_code == 200
    assert [customer["customer_code"] for customer in response.json()] == ["REAL-1001"]
    assert client.get("/customers").status_code == 401
    customer_id = response.json()[0]["id"]
    provenance = client.get(
        f"/customers/{customer_id}/provenance",
        headers={"Authorization": f"Bearer {analyst_token}"},
    )
    assert provenance.status_code == 200
    assert provenance.json()["source"] == "core.customers"
    assert provenance.json()["audit"][0]["event_type"] == "customer.registered"


def test_campaign_launch_enqueues_simulated_batch_job(client: TestClient, monkeypatch):
    token = token_for(client, "campaign@example.com")
    correlation_id = "campaign-lifecycle-2026-10"
    create_headers = {
        "Authorization": f"Bearer {token}",
        "X-Correlation-ID": correlation_id,
    }
    headers = {"Authorization": f"Bearer {token}"}
    admin_headers = {
        "Authorization": f"Bearer {token_for(client, 'admin@example.com')}"
    }
    unmapped_customer = client.post(
        "/customers",
        headers=admin_headers,
        json={
            "customer_code": "UNMAPPED-CAMPAIGN-001",
            "full_name": "Unmapped Campaign Customer",
            "email": "unmapped-campaign@example.com",
            "segment": "Enterprise VIP",
        },
    )
    assert unmapped_customer.status_code == 201
    monitoring = client.get("/monitoring/dashboard", headers=headers)
    assert monitoring.status_code == 200
    assert monitoring.json()["audit"] == []
    created = client.post(
        "/campaigns",
        headers=create_headers,
        json={
            "name": "October return",
            "target_segment": "Enterprise VIP",
            "channel": "email_sim",
        },
    )
    assert created.status_code == 201
    campaign_id = created.json()["id"]
    assert created.json()["status"] == "Draft"
    # Free-text drafts are no longer accepted at creation; a message version is required.
    legacy_draft = client.post(
        "/campaigns",
        headers=create_headers,
        json={
            "name": "Legacy draft",
            "target_segment": "Enterprise VIP",
            "channel": "email_sim",
            "message_draft": "Not allowed anymore",
        },
    )
    assert legacy_draft.status_code == 422
    # Launch/approval are blocked until a human approved the latest message version.
    blocked = client.post(f"/campaigns/{campaign_id}/request-approval", headers=headers)
    assert blocked.status_code == 409
    assert "MESSAGE_NOT_APPROVED" in blocked.json()["detail"]
    version = client.post(
        f"/campaigns/{campaign_id}/message-versions",
        headers=headers,
        json={"body": "A considered offer for your next visit."},
    )
    assert version.status_code == 201
    version_id = version.json()["id"]
    # Separation of duties: the creator cannot approve their own message version.
    assert (
        client.post(
            f"/campaigns/{campaign_id}/message-versions/{version_id}/approve",
            headers=headers,
        ).status_code
        == 409
    )
    version_approved = client.post(
        f"/campaigns/{campaign_id}/message-versions/{version_id}/approve",
        headers=admin_headers,
    )
    assert version_approved.status_code == 200
    assert version_approved.json()["status"] == "APPROVED"
    submitted = client.post(
        f"/campaigns/{campaign_id}/request-approval", headers=headers
    )
    assert submitted.status_code == 200
    assert submitted.json()["status"] == "PendingApproval"
    assert (
        client.post(f"/campaigns/{campaign_id}/launch", headers=headers).status_code
        == 409
    )
    analyst_headers = {
        "Authorization": f"Bearer {token_for(client, 'analyst@example.com')}",
    }
    assert (
        client.post(
            f"/campaigns/{campaign_id}/approve", headers=analyst_headers
        ).status_code
        == 403
    )
    # Separation of duties on campaign approval: creator may not approve.
    self_approval = client.post(f"/campaigns/{campaign_id}/approve", headers=headers)
    assert self_approval.status_code == 409
    approved = client.post(f"/campaigns/{campaign_id}/approve", headers=admin_headers)
    assert approved.status_code == 200
    assert approved.json()["status"] == "Approved"
    launched = client.post(f"/campaigns/{campaign_id}/launch", headers=headers)
    assert launched.status_code == 200
    assert launched.json()["status"] == "Active"
    monkeypatch.setattr(worker_tasks, "SessionLocal", app.state.audit_session_factory)
    with app.state.audit_session_factory() as db:
        job = db.query(BatchJob).filter(BatchJob.kind == "campaign_execution").one()
        assert job.payload["channel_simulator"] is True
        assert job.payload["batch_job_id"] == job.id
        assert job.status == "queued"
        assert db.query(Campaign).count() == 1
        assert db.query(Customer).count() == 1
    assert process_one(
        app.state.audit_session_factory,
        handler_executor=inline_executor,
    )
    with app.state.audit_session_factory() as db:
        job = db.query(BatchJob).filter(BatchJob.kind == "campaign_execution").one()
        assert job.status == "completed"
        assert job.result["delivery_mode"] == "simulated"
        assert job.result["external_delivery"] is False
        assert job.result["identity_mapping_skipped_count"] == 1
        measurement = db.query(CampaignMeasurement).one()
        assert measurement.execution_job_id == job.id
        assert measurement.measurement_status == "AWAITING_OUTCOMES"
        assert measurement.observed_value is None
        assert measurement.incremental_value is None
        trace = (
            db.query(AuditEvent)
            .filter(AuditEvent.correlation_id == correlation_id)
            .all()
        )
        assert {event.event_type for event in trace} >= {
            "campaign.created",
            "campaign.submitted_for_approval",
            "campaign.approved",
            "campaign.launched",
            "batch.started",
            "batch.completed",
        }
    decision_headers = {
        "Authorization": f"Bearer {token_for(client, 'analyst@example.com')}"
    }
    reconstructed = client.get(
        f"/audit/decision-trace/{correlation_id}", headers=decision_headers
    )
    assert reconstructed.status_code == 200
    assert len(reconstructed.json()["audit_events"]) >= 7


def test_campaign_create_rejects_boolean_ab_test_ratio(client: TestClient):
    token = token_for(client, "campaign@example.com")
    response = client.post(
        "/campaigns",
        headers={"Authorization": f"Bearer {token}"},
        json={
            "name": "Boolean ratio campaign",
            "target_segment": "ACTIVE",
            "channel": "email_sim",
            "ab_test_ratio": True,
        },
    )
    assert response.status_code == 422


def test_campaign_create_accepts_integral_float_ab_test_ratio(client: TestClient):
    token = token_for(client, "campaign@example.com")
    response = client.post(
        "/campaigns",
        headers={"Authorization": f"Bearer {token}"},
        json={
            "name": "Integral ratio campaign",
            "target_segment": "ACTIVE",
            "channel": "email_sim",
            "ab_test_ratio": 9.0,
        },
    )
    assert response.status_code == 201
    assert response.json()["ab_test_ratio"] == 9


def test_campaign_create_accepts_integral_float_nba_decision_id(client: TestClient):
    token = token_for(client, "campaign@example.com")
    response = client.post(
        "/campaigns",
        headers={"Authorization": f"Bearer {token}"},
        json={
            "name": "Integral NBA decision id",
            "target_segment": "ACTIVE",
            "channel": "email_sim",
            "nba_decision_id": 2_147_483_647.0,
        },
    )
    assert response.status_code == 404
    assert response.json()["detail"] == "NBA recommendation not found"


def test_campaign_recommendation_cannot_be_linked_twice(client: TestClient):
    admin_headers = {
        "Authorization": f"Bearer {token_for(client, 'admin@example.com')}"
    }
    customer = client.post(
        "/customers",
        headers=admin_headers,
        json={
            "customer_code": "CAMPAIGN-LINK-001",
            "full_name": "Campaign Link Customer",
            "email": "campaign-link@example.com",
            "segment": "Premium",
        },
    )
    assert customer.status_code == 201
    recommendation_id = seed_proposed_decision(
        customer.json()["id"],
        correlation_id="campaign-link-test",
        recommended_action="Send a retention offer",
        rationale={"reason": "Customer requested follow-up"},
    )
    campaign_headers = {
        "Authorization": f"Bearer {token_for(client, 'campaign@example.com')}"
    }
    payload = {
        "name": "Linked recommendation campaign",
        "target_segment": "Premium",
        "channel": "email_sim",
        "nba_decision_id": recommendation_id,
    }
    created = client.post("/campaigns", headers=campaign_headers, json=payload)
    duplicate = client.post("/campaigns", headers=campaign_headers, json=payload)
    assert created.status_code == 201
    assert duplicate.status_code == 409
    assert duplicate.json()["detail"] == (
        "NBA recommendation is already linked to a campaign"
    )


def test_job_create_rejects_boolean_max_attempts(client: TestClient):
    token = token_for(client, "admin@example.com")
    response = client.post(
        "/jobs",
        headers={"Authorization": f"Bearer {token}"},
        json={"kind": "test", "max_attempts": True},
    )
    assert response.status_code == 422


def test_job_create_accepts_integral_float_max_attempts(client: TestClient):
    token = token_for(client, "admin@example.com")
    response = client.post(
        "/jobs",
        headers={"Authorization": f"Bearer {token}"},
        json={"kind": "test", "max_attempts": 2.0},
    )
    assert response.status_code == 202
    assert response.json()["max_attempts"] == 2


def test_job_idempotency_replay_and_conflicting_payload(client: TestClient):
    headers = {"Authorization": f"Bearer {token_for(client, 'admin@example.com')}"}
    payload = {
        "kind": "idempotency-test",
        "payload": {"source": "batch-a"},
        "idempotency_key": "job:test:batch-a",
    }

    created = client.post("/jobs", headers=headers, json=payload)
    replay = client.post("/jobs", headers=headers, json=payload)
    conflict = client.post(
        "/jobs",
        headers=headers,
        json={**payload, "payload": {"source": "batch-b"}},
    )

    assert created.status_code == 202
    assert replay.status_code == 202
    assert replay.json()["id"] == created.json()["id"]
    assert conflict.status_code == 409
    assert "different job content" in conflict.json()["detail"]


def test_queued_job_can_be_cancelled_and_running_job_can_request_cancellation(
    client: TestClient,
):
    headers = {"Authorization": f"Bearer {token_for(client, 'admin@example.com')}"}
    queued = client.post("/jobs", headers=headers, json={"kind": "queued-cancel"})
    assert queued.status_code == 202
    cancelled = client.post(f"/jobs/{queued.json()['id']}/cancel", headers=headers)
    assert cancelled.status_code == 200
    assert cancelled.json()["status"] == "cancelled"

    with app.state.audit_session_factory() as db:
        running_job = BatchJob(
            kind="running-cancel",
            status="running",
            claim_token="active-claim",
            payload={},
            created_by=1,
        )
        db.add(running_job)
        db.commit()
        running_id = running_job.id

    requested = client.post(f"/jobs/{running_id}/cancel", headers=headers)
    assert requested.status_code == 200
    assert requested.json()["status"] == "cancel_requested"


def test_identity_manual_review_requires_reviewer_role(client: TestClient):
    operator = Role(name="operator")
    with app.state.audit_session_factory() as db:
        db.add(operator)
        db.flush()
        db.add(
            User(
                email="operator@example.com",
                password_hash=hash_password("correct-horse-battery"),
                roles=[operator],
            )
        )
        db.commit()
    operator_token = token_for(client, "operator@example.com")
    headers = {"Authorization": f"Bearer {operator_token}"}
    queued = client.post(
        "/identity-reviews",
        headers=headers,
        json={
            "subject_reference": "CRM-88",
            "candidate_references": ["POS-14"],
            "confidence": 0.74,
            "reason": "Same phone number, conflicting member records",
        },
    )
    assert queued.status_code == 201
    review_id = queued.json()["id"]
    assert (
        client.get("/identity-reviews", headers=headers).json()[0]["status"]
        == "pending"
    )
    analyst_headers = {
        "Authorization": f"Bearer {token_for(client, 'analyst@example.com')}"
    }
    decided = client.post(
        f"/identity-reviews/{review_id}/decision",
        headers=analyst_headers,
        json={"decision": "merge", "note": "Same verified phone and member record"},
    )
    assert decided.status_code == 200
    assert decided.json()["decision"] == "merge"


def test_nba_override_and_monitoring_dashboard(client: TestClient):
    admin_headers = {
        "Authorization": f"Bearer {token_for(client, 'admin@example.com')}"
    }
    customer = client.post(
        "/customers",
        headers=admin_headers,
        json={
            "customer_code": "REAL-NBA",
            "full_name": "NBA Customer",
            "email": "nba@example.com",
            "segment": "Premium",
        },
    )
    assert customer.status_code == 201
    correlation_id = "nba-human-override-4821"
    recommendation_id = seed_proposed_decision(
        customer.json()["id"],
        correlation_id=correlation_id,
        recommended_action="Send welcome offer",
        rationale={"score": 0.82},
    )
    campaign_headers = {
        "Authorization": f"Bearer {token_for(client, 'campaign@example.com')}"
    }
    override = client.post(
        f"/governance/nba-decisions/{recommendation_id}/override",
        headers=campaign_headers,
        json={
            "selected_action": "Offer a service consultation",
            "override_reason": "Customer requested advice instead",
        },
    )
    assert override.status_code == 200
    decision_headers = {
        "Authorization": f"Bearer {token_for(client, 'analyst@example.com')}"
    }
    trace = client.get(
        f"/audit/decision-trace/{correlation_id}", headers=decision_headers
    )
    assert trace.status_code == 200
    assert [item["trigger_event"] for item in trace.json()["decision_steps"]] == [
        "nba.recommended",
        "nba.human_override",
    ]
    with app.state.audit_session_factory() as db:
        assert db.query(HumanOverride).count() == 1
        assert db.query(DecisionTrace).count() == 2
        linked_events = (
            db.query(AuditEvent)
            .filter(AuditEvent.correlation_id == correlation_id)
            .all()
        )
        assert any(event.event_type == "nba.human_override" for event in linked_events)
    drift = client.post(
        "/monitoring/drift",
        headers=admin_headers,
        json={
            "model_name": "retention-v1",
            "metric_name": "psi",
            "metric_value": 0.31,
            "threshold": 0.2,
        },
    )
    assert drift.status_code == 201
    dashboard = client.get("/monitoring/dashboard", headers=admin_headers)
    assert dashboard.status_code == 200
    assert dashboard.json()["drift"][0]["status"] == "drift"
    assert dashboard.json()["audit"]


def test_governance_reconstruction_uses_persisted_decision_trace(client: TestClient):
    admin_token = token_for(client, "admin@example.com")
    correlation_id = "why-did-this-happen-29"
    headers = {
        "Authorization": f"Bearer {admin_token}",
        "X-Correlation-ID": correlation_id,
    }
    customer = client.post(
        "/customers",
        headers=headers,
        json={
            "customer_code": "REAL-TRACE",
            "full_name": "Trace Customer",
            "email": "trace@example.com",
            "segment": "Premium",
        },
    )
    assert customer.status_code == 201
    link_approved_golden_identity(customer.json()["id"], "REAL-TRACE")
    created = client.post(
        "/decisions/next-best-actions/evaluate",
        headers=headers,
        json={"customer_id": customer.json()["id"]},
    )
    assert created.status_code == 201
    assert created.json()["selected_action"] == "NO_ACTION"
    analyst_headers = {
        "Authorization": f"Bearer {token_for(client, 'analyst@example.com')}"
    }
    response = client.get(
        f"/governance/reconstruct/{correlation_id}", headers=analyst_headers
    )
    assert response.status_code == 200
    result = response.json()
    assert result["decision_output"]["action"] == "NO_ACTION"
    assert result["model_inputs"]["unavailable_sources"]
    assert result["model_inputs"]["selected_action_id"] == "NO_ACTION"
    assert result["audit_events"]
    assert result["reconstructed_in_seconds"] < 300


@pytest.mark.parametrize(
    ("method", "url"),
    [
        ("GET", "/jobs/3340959425410"),
        ("GET", "/customers/36893488147419103233"),
        ("GET", "/customers/36893488147419103233/provenance"),
        ("GET", "/decisions/next-best-actions?customer_id=1066596672191326978048"),
        ("POST", "/campaigns/1503138654512/launch"),
        ("POST", "/governance/identity-reviews/617829851819/resolve"),
    ],
)
def test_out_of_range_ids_return_validation_errors(client, method, url):
    token = token_for(client, "admin@example.com")
    response = client.request(
        method,
        url,
        headers={"Authorization": f"Bearer {token}"},
        json=(
            {"decision": "approved"} if method == "POST" and "resolve" in url else None
        ),
    )
    assert response.status_code == 422


def test_options_uses_static_endpoint_methods(client):
    response = client.options("/customers/seed")
    assert response.status_code == 204
    allow = {item.strip() for item in response.headers["allow"].split(",")}
    assert "POST" in allow
    assert "GET" not in allow
    seed_operation = client.get("/openapi.json").json()["paths"]["/customers/seed"][
        "post"
    ]
    assert seed_operation["deprecated"] is True


def test_invalid_role_and_resolution_decision_are_documented_validation(client):
    token = token_for(client, "admin@example.com")
    headers = {"Authorization": f"Bearer {token}"}
    role_response = client.post(
        "/auth/users",
        headers=headers,
        json={
            "email": "invalid-role@example.com",
            "password": "long-enough-password-123",
            "roles": ["nonexistent"],
        },
    )
    assert role_response.status_code == 422
    invalid_decision = client.post(
        "/governance/identity-reviews/1/resolve",
        headers=headers,
        json={"decision": "merge"},
    )
    assert invalid_decision.status_code == 422


def test_bool_is_not_accepted_as_float_metric(client):
    token = token_for(client, "admin@example.com")
    response = client.post(
        "/monitoring/drift",
        headers={"Authorization": f"Bearer {token}"},
        json={
            "model_name": "sample",
            "metric_name": "PSI",
            "metric_value": 0,
            "threshold": False,
        },
    )
    assert response.status_code == 422


def test_schemathesis_regressions_round2(client):
    # A static POST route must not be swallowed by GET /customers/{customer_id}.
    unsupported = client.get("/customers/seed")
    assert unsupported.status_code == 405
    assert "POST" in unsupported.headers["allow"]

    token = token_for(client, "admin@example.com")
    headers = {"Authorization": f"Bearer {token}"}

    # Pydantic must not silently coerce numeric flags to booleans.
    invalid_approval = client.post(
        "/governance/campaigns/1/approval",
        headers=headers,
        json={"approved": 0},
    )
    assert invalid_approval.status_code == 422

    # Missing references must not trigger a PostgreSQL FK violation (500).
    payload = {
        "campaign_id": 51359,
        "metric_name": "clicks",
        "observed_value": 1.0,
        "incremental_value": 1.0,
    }
    missing = client.post(
        "/monitoring/measurements",
        headers=headers,
        json=payload,
    )
    assert missing.status_code == 404

    # Integral JSON floats match OpenAPI integer; unknown campaign is 404.
    payload["campaign_id"] = 64.0
    missing_integral_id = client.post(
        "/monitoring/measurements", headers=headers, json=payload
    )
    assert missing_integral_id.status_code == 404


@pytest.mark.parametrize(
    ("url", "params"),
    [
        ("/customers", {"q": "A\x00B"}),
        ("/customers", {"segment": "VIP\x00X"}),
        ("/customers", {"churn_risk": "Low\x00X"}),
        ("/audit/events", {"method": "GET\x00"}),
        ("/audit/trace/abc%00def", None),
        ("/audit/decision-trace/abc%00def", None),
        ("/governance/reconstruct/abc%00def", None),
    ],
)
def test_postgresql_nul_bytes_rejected_before_database(client, url, params):
    token = token_for(client, "admin@example.com")
    response = client.get(
        url, params=params, headers={"Authorization": f"Bearer {token}"}
    )
    assert response.status_code == 422
    assert isinstance(response.json()["detail"], list)


def test_customer_search_still_accepts_normal_text(client):
    token = token_for(client, "admin@example.com")
    response = client.get(
        "/customers",
        params={"q": "Budi", "segment": "Enterprise VIP", "churn_risk": "Low"},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert response.status_code == 200
    schema = client.get("/openapi.json").json()
    fields = schema["paths"]["/customers"]["get"]["parameters"]
    assert all(
        "pattern"
        in next(
            part for part in item["schema"]["anyOf"] if part.get("type") == "string"
        )
        for item in fields
        if item["name"] in {"q", "segment", "churn_risk"}
    )


def test_measurement_integral_float_campaign_id(client):
    token = token_for(client, "admin@example.com")
    headers = {"Authorization": f"Bearer {token}"}

    created = client.post(
        "/campaigns",
        headers=headers,
        json={
            "name": "Integral float test",
            "target_segment": "Enterprise VIP",
            "channel": "email_sim",
        },
    )
    assert created.status_code == 201
    campaign_id = created.json()["id"]
    payload = {
        "campaign_id": float(campaign_id),
        "metric_name": "clicks",
        "observed_value": 1.0,
        "incremental_value": 0.5,
    }
    accepted = client.post("/monitoring/measurements", headers=headers, json=payload)
    assert accepted.status_code == 201

    # Preserve the range check, strict boolean rejection, and non-integer rejection.
    for invalid_id in (True, False, 1.5, "1", 2147483648.0):
        payload["campaign_id"] = invalid_id
        rejected = client.post(
            "/monitoring/measurements", headers=headers, json=payload
        )
        assert rejected.status_code == 422, (invalid_id, rejected.text)

    payload["campaign_id"] = 262144.0
    missing = client.post("/monitoring/measurements", headers=headers, json=payload)
    assert missing.status_code == 404

    schema = client.get("/openapi.json").json()
    campaign_schema = schema["components"]["schemas"]["MeasurementCreate"][
        "properties"
    ]["campaign_id"]
    assert campaign_schema["type"] == "integer"
    measurement_branches = schema["components"]["schemas"]["MeasurementCreate"]["oneOf"]
    assert len(measurement_branches) == 4
    assert {
        branch["properties"]["measurement_status"]["const"]
        for branch in measurement_branches
    } == {"COMPUTED", "AWAITING_OUTCOMES", "CONTROL_GROUP_EMPTY"}


def test_measurement_with_missing_values_is_recorded_as_awaiting_outcomes(client):
    token = token_for(client, "admin@example.com")
    headers = {"Authorization": f"Bearer {token}"}
    created = client.post(
        "/campaigns",
        headers=headers,
        json={
            "name": "Awaiting outcomes measurement test",
            "target_segment": "Enterprise VIP",
            "channel": "email_sim",
        },
    )
    assert created.status_code == 201
    campaign_id = created.json()["id"]

    recorded = client.post(
        "/monitoring/measurements",
        headers=headers,
        json={
            "campaign_id": campaign_id,
            "metric_name": "campaign_outcomes",
            "observed_value": None,
            "incremental_value": None,
            "source_mode": "unclassified",
            "measurement_status": "COMPUTED",
        },
    )
    assert recorded.status_code == 201

    dashboard = client.get("/monitoring/dashboard", headers=headers)
    assert dashboard.status_code == 200
    measurement = next(
        item
        for item in dashboard.json()["campaign_measurements"]
        if item["campaign_id"] == campaign_id and item["metric"] == "campaign_outcomes"
    )
    assert measurement["measurement_status"] == "AWAITING_OUTCOMES"
    assert measurement["observed"] is None
    assert measurement["incremental"] is None


def test_email_schema_pattern_handles_many_subdomains():
    from api.validation import EMAIL_SCHEMA_PATTERN

    email = f"person@{'.'.join(['a'] * 25)}.example.com"
    assert re.fullmatch(EMAIL_SCHEMA_PATTERN, email) is not None


def test_campaign_rejects_non_simulator_channel(client):
    headers = {
        "Authorization": f"Bearer {token_for(client, 'campaign@example.com')}",
    }
    response = client.post(
        "/campaigns",
        headers=headers,
        json={
            "name": "Invalid channel campaign",
            "target_segment": "Enterprise VIP",
            "channel": "email",
            "message_draft": "Should be rejected at API validation.",
        },
    )
    assert response.status_code == 422


def test_governance_campaign_approval_blocks_self_approval(client):
    cm_headers = {
        "Authorization": f"Bearer {token_for(client, 'campaign@example.com')}",
    }
    admin_headers = {
        "Authorization": f"Bearer {token_for(client, 'admin@example.com')}",
    }
    created = client.post(
        "/campaigns",
        headers=cm_headers,
        json={
            "name": "Dual control check",
            "target_segment": "Enterprise VIP",
            "channel": "email_sim",
        },
    )
    assert created.status_code == 201
    campaign_id = created.json()["id"]
    draft_ver = client.post(
        f"/campaigns/{campaign_id}/messages",
        headers=cm_headers,
        json={"body": "Requires independent approver."},
    )
    assert draft_ver.status_code == 201
    ver_id = draft_ver.json()["id"]
    approved_ver = client.post(
        f"/campaigns/{campaign_id}/messages/{ver_id}/approve",
        headers=admin_headers,
        json={"decision": "approved", "note": "Message approved"},
    )
    assert approved_ver.status_code == 200
    submitted = client.post(
        f"/campaigns/{campaign_id}/request-approval", headers=cm_headers
    )
    assert submitted.status_code == 200

    self_approve = client.post(
        f"/governance/campaigns/{campaign_id}/approval",
        headers=cm_headers,
        json={"approved": True, "review_comment": "Self approval attempt"},
    )
    assert self_approve.status_code == 409

    peer_approve = client.post(
        f"/governance/campaigns/{campaign_id}/approval",
        headers=admin_headers,
        json={"approved": True, "review_comment": "Approved by independent admin"},
    )
    assert peer_approve.status_code == 200
    assert peer_approve.json()["status"] == "Approved"


def test_golden_customers_reads_live_identity_status_over_stale_snapshot(client):
    from datetime import datetime, timezone

    from api.models import GoldenCustomer, ProfileSnapshot, RegistryVersion

    now = datetime(2026, 12, 5, tzinfo=timezone.utc)
    with app.state.audit_session_factory() as db:
        db.add(
            RegistryVersion(
                version_tag="reg-v1-live-test",
                algorithm="rule-v1",
            )
        )
        db.add(
            GoldenCustomer(
                golden_customer_id="GC-LIVE-001",
                first_source_batch_id="batch-live-001",
                anchor_source_id="CRM-LIVE-001",
                status="APPROVED",
            )
        )
        db.add(
            ProfileSnapshot(
                golden_customer_id="GC-LIVE-001",
                cutoff_at=now,
                generated_at=now,
                identity_registry_version="reg-v1-live-test",
                rule_version="c360-v1",
                source_batch_id="batch-live-001",
                identity_status="PROVISIONAL",
                source_identity_count=1,
                first_join_date=now.date(),
                transaction_count=3,
                retained_revenue=150000,
                visit_count=2,
                renewal_count=1,
            )
        )
        db.commit()

    headers = {
        "Authorization": f"Bearer {token_for(client, 'analyst@example.com')}",
    }
    resp = client.get(
        "/customers/golden?source_batch_id=batch-live-001", headers=headers
    )
    assert resp.status_code == 200
    rows = resp.json()
    assert len(rows) == 1
    assert rows[0]["golden_customer_id"] == "GC-LIVE-001"
    assert rows[0]["identity_status"] == "APPROVED"


def test_monitoring_dashboard_distinguishes_not_configured_healthy_and_warning(client):
    headers = {
        "Authorization": f"Bearer {token_for(client, 'admin@example.com')}",
    }
    empty_resp = client.get("/monitoring/dashboard", headers=headers)
    assert empty_resp.status_code == 200
    empty_body = empty_resp.json()
    assert empty_body["health_status"] == "not_configured"
    assert empty_body["section_status"]["drift"] == "available"
    assert empty_body["section_status"]["pipeline_runs"] == "available"

    ok_metric = client.post(
        "/monitoring/drift",
        headers=headers,
        json={
            "model_name": "churn-v1",
            "metric_name": "psi",
            "metric_value": 0.05,
            "threshold": 0.2,
        },
    )
    assert ok_metric.status_code == 201
    healthy_resp = client.get("/monitoring/dashboard", headers=headers)
    assert healthy_resp.status_code == 200
    assert healthy_resp.json()["health_status"] == "healthy"

    drift_metric = client.post(
        "/monitoring/drift",
        headers=headers,
        json={
            "model_name": "churn-v1",
            "metric_name": "psi",
            "metric_value": 0.35,
            "threshold": 0.2,
        },
    )
    assert drift_metric.status_code == 201
    warning_resp = client.get("/monitoring/dashboard", headers=headers)
    assert warning_resp.status_code == 200
    assert warning_resp.json()["health_status"] == "warning"


def test_safe_exception_middleware_returns_503_on_pool_timeout_and_preserves_correlation_id():
    import asyncio

    from sqlalchemy.exc import TimeoutError as SQLAlchemyTimeoutError

    from api.diagnostics import SafeExceptionMiddleware

    async def failing_db_app(scope, receive, send):
        scope["state"]["request_id"] = "req-pool-503"
        scope["state"]["correlation_id"] = "corr-pool-503"
        raise SQLAlchemyTimeoutError("QueuePool limit reached")

    messages = []

    async def send(msg):
        messages.append(msg)

    async def receive():
        return {"type": "http.request", "body": b""}

    scope = {
        "type": "http",
        "method": "GET",
        "path": "/customers/golden",
        "headers": [],
        "query_string": b"",
        "scheme": "http",
        "server": ("test", 80),
        "state": {},
    }
    asyncio.run(SafeExceptionMiddleware(failing_db_app)(scope, receive, send))
    start = next(m for m in messages if m["type"] == "http.response.start")
    assert start["status"] == 503
    resp_headers = {k.decode().lower(): v.decode() for k, v in start["headers"]}
    assert resp_headers["x-request-id"] == "req-pool-503"
    assert resp_headers["x-correlation-id"] == "corr-pool-503"
    assert resp_headers["retry-after"] == "2"


def test_list_nba_decisions_uses_single_join_without_n_plus_one(client):
    from sqlalchemy import event

    from api.models import Customer, NBADecision

    with app.state.audit_session_factory() as db:
        for i in range(15):
            cust = Customer(
                customer_code=f"NBA-JOIN-{i:03d}",
                full_name=f"NBA Customer {i}",
                email=f"nba-join-{i}@example.com",
                segment="Active",
                is_demo=False,
            )
            db.add(cust)
            db.flush()
            db.add(
                NBADecision(
                    customer_id=cust.id,
                    recommended_action="RETENTION_OFFER",
                    rationale={"reason": "test"},
                    status="proposed",
                )
            )
        db.commit()

    headers = {
        "Authorization": f"Bearer {token_for(client, 'admin@example.com')}",
    }
    engine = app.state.audit_session_factory.kw["bind"]
    select_statements = []

    def count_selects(conn, cursor, statement, parameters, context, executemany):
        if statement.lstrip().upper().startswith("SELECT"):
            select_statements.append(statement)

    event.listen(engine, "before_cursor_execute", count_selects)
    try:
        resp = client.get("/governance/nba-decisions", headers=headers)
    finally:
        event.remove(engine, "before_cursor_execute", count_selects)

    assert resp.status_code == 200
    assert len(resp.json()) >= 15
    # Auth query + 1 joined NBADecision/Customer query (no 15x N+1 db.get loop).
    assert (
        len(select_statements) <= 3
    ), f"Expected <=3 SELECTs, got {len(select_statements)}"


def test_api_responses_include_baseline_security_headers(client):
    resp = client.get("/health")
    assert resp.status_code == 200
    assert resp.headers.get("x-content-type-options") == "nosniff"
    assert resp.headers.get("x-frame-options") == "DENY"
    assert resp.headers.get("referrer-policy") == "strict-origin-when-cross-origin"
    assert (
        resp.headers.get("permissions-policy")
        == "camera=(), microphone=(), geolocation=()"
    )
