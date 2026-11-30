"""The Jalan B demo script runs end to end against the real API (SYNTHETIC data)."""

import json
import os

os.environ["JWT_SECRET"] = "test-only-secret-that-is-long-enough-for-hmac"
os.environ["DATABASE_URL"] = "sqlite://"

from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from api.database import SQLITE_SCHEMA_TRANSLATE_MAP, Base, get_db
from api.main import app
from api.models import (
    Customer,
    GoldenCustomer,
    RegistryVersion,
    Role,
    SourceIdentityMapping,
    User,
)
from api.security import hash_password
from scripts.demo_synthetic_score_flow import (
    LABEL,
    _artifact,
    _safe_login_error,
    run_demo,
)


@pytest.fixture
def demo_env():
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    ).execution_options(schema_translate_map=SQLITE_SCHEMA_TRANSLATE_MAP)
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    customers = {}
    with factory.begin() as db:
        admin, analyst = Role(name="admin"), Role(name="analyst")
        db.add_all([admin, analyst])
        for name, role in (
            ("author", admin),
            ("reviewer", analyst),
            ("decider", admin),
        ):
            db.add(
                User(
                    email=f"{name}@example.com",
                    password_hash=hash_password("correct-horse-battery"),
                    roles=[role],
                )
            )
        db.add(RegistryVersion(version_tag="synthetic-v1", algorithm="exact"))
        for key in "ABC":
            golden = str(uuid4())
            code = f"SINTETIS-{key}"
            db.add(
                GoldenCustomer(
                    golden_customer_id=golden,
                    first_source_batch_id="synthetic-batch",
                    anchor_source_id=code,
                    status="APPROVED",
                )
            )
            db.flush()
            customer = Customer(
                customer_code=code,
                full_name=f"Pelanggan {code}",
                email=f"{code.lower()}@example.com",
                segment="test",
                is_demo=False,
                golden_customer_id=golden,
            )
            db.add(customer)
            db.add(
                SourceIdentityMapping(
                    source_customer_id=code,
                    golden_customer_id=golden,
                    registry_version="synthetic-v1",
                    source_batch_id="synthetic-batch",
                    assignment_type="EXACT",
                )
            )
            db.flush()
            customers[key] = {"golden_id": golden, "customer_id": customer.id}

    def override_db():
        with factory() as db:
            yield db

    app.dependency_overrides[get_db] = override_db
    app.state.audit_session_factory = factory
    try:
        with TestClient(app) as client:
            tokens = {}
            for name in ("author", "reviewer", "decider"):
                login = client.post(
                    "/auth/login",
                    json={
                        "email": f"{name}@example.com",
                        "password": "correct-horse-battery",
                    },
                )
                assert login.status_code == 200, login.text
                tokens[name] = login.json()["access_token"]

            def call(method, path, body, token, correlation_id):
                response = client.request(
                    method,
                    path,
                    json=body,
                    headers={
                        "Authorization": f"Bearer {token}",
                        "X-Correlation-ID": correlation_id,
                    },
                )
                return (
                    response.status_code,
                    response.json(),
                    response.headers.get("X-Correlation-ID"),
                )

            yield call, tokens, customers
    finally:
        app.dependency_overrides.clear()
        del app.state.audit_session_factory
        engine.dispose()


def test_demo_shows_three_score_states_and_revocation(demo_env):
    call, tokens, customers = demo_env
    log = run_demo(call, tokens, customers)
    by_step = {item["name"]: item for item in log["steps"]}

    assert log["status"] == "COMPLETED"
    assert log["synthetic_label"] == LABEL
    assert log["run_id"] is not None
    assert log["model_version"] == "SINTETIS-churn-demo-1"
    assert all(
        item["correlation_id"] == log["correlation_id"]
        and item["response_correlation_id"] == log["correlation_id"]
        and item["correlation_status"] == "MATCH"
        for item in log["steps"]
        if item["http_outcome"] in ("SUCCESS", "HTTP_ERROR")
    )
    assert by_step["Import synthetic prediction run"]["http_status"] == 201
    assert (
        by_step["Import synthetic prediction run"]["actual_response"]["usage_approved"]
        is None
    )
    assert by_step["Independent review"]["http_status"] == 200
    assert by_step["Independent review"]["actual_response"]["usage_approved"] is None
    assert by_step["Grant usage permission"]["http_status"] == 200
    assert by_step["Revoke usage permission"]["http_status"] == 200

    def state(step):
        item = by_step[step]
        assert item["http_status"] == 201, item["actual_response"]
        assert item["validation"] == "MATCH"
        return item["actual_response"]["score_state"]

    assert state("NBA evaluation before review — A") == "SCORE_PRESENT_NOT_APPROVED"
    assert state("NBA evaluation before review — B") == "SCORE_PRESENT_NOT_APPROVED"
    before_review_b = by_step["NBA evaluation before review — B"]["actual_response"]
    assert before_review_b["score_unavailable_reason"] == "MODEL_RUN_NOT_REVIEWED"
    assert state("NBA evaluation after grant — A") == "SCORE_READY"
    assert state("NBA evaluation after grant — B") == "SCORE_PRESENT_NOT_APPROVED"
    after_grant_b = by_step["NBA evaluation after grant — B"]["actual_response"]
    assert after_grant_b["score_unavailable_reason"] == "SCORE_FIELDS_INCOMPLETE"
    assert after_grant_b["serving_ready"] is False
    assert state("NBA evaluation after grant — C") == "SCORE_MISSING"
    assert state("NBA evaluation after revoke — A") == "SCORE_PRESENT_NOT_APPROVED"
    # Consent/complaints/eligibility are not wired: no fabricated action value.
    assert (
        by_step["NBA evaluation after grant — A"]["actual_response"]["expected_value"]
        is None
    )
    reconstruction = by_step["Audit reconstruction"]
    assert reconstruction["validation"] == "MATCH"
    assert reconstruction["correlation_status"] == "MATCH"
    assert set(log["evidence"]["required_event_types_missing"]) == set()


def test_synthetic_artifact_b_is_partial_not_missing():
    artifact = _artifact(CUSTOMERS)
    row_b = next(row for row in artifact["records"] if row["customer_id"] == "golden-B")

    assert row_b["score"] == 0.55
    assert row_b["propensity_renew"] is None
    assert row_b["clv_amount"] is None
    assert artifact["manifest"]["serving_ready"] is False
    assert artifact["manifest"]["approved"] is False


def test_customer_b_expected_states_match_partial_score_gate():
    call, _ = fake_demo_call()
    result = run_demo(call, TOKENS, CUSTOMERS)
    steps = {item["name"]: item for item in result["steps"]}

    before_review = steps["NBA evaluation before review — B"]
    after_grant = steps["NBA evaluation after grant — B"]
    assert result["status"] == "COMPLETED"
    assert before_review["actual_response"]["score_state"] == (
        "SCORE_PRESENT_NOT_APPROVED"
    )
    assert before_review["validation"] == "MATCH"
    assert after_grant["actual_response"]["score_state"] == (
        "SCORE_PRESENT_NOT_APPROVED"
    )
    assert after_grant["validation"] == "MATCH"


def test_login_error_summary_omits_untrusted_or_sensitive_details():
    assert _safe_login_error({"detail": "Invalid email or password"}) == (
        "Invalid email or password"
    )
    assert _safe_login_error({"detail": "token=secret-value"}) == (
        "API returned an error detail; omitted from evidence for safety."
    )


def fake_demo_call(
    *,
    fail_path=None,
    fail_status=503,
    fail_phase=None,
    fail_occurrence=1,
    raise_path=None,
    mismatch_correlation=False,
    missing_correlation=False,
):
    calls = []
    run = {
        "id": 71,
        "submitted_by": 10,
        "review_status": "pending_review",
        "usage_approved": None,
        "model_author": None,
    }
    events = []

    def call(method, path, body, token, correlation_id):
        calls.append((method, path, body, token, correlation_id))
        response_correlation = (
            None
            if missing_correlation
            else "different-id" if mismatch_correlation else correlation_id
        )
        failure_count = sum(existing[1] == path for existing in calls)
        if path == raise_path:
            raise TimeoutError("isolated test timeout")
        should_fail = path == fail_path and failure_count == fail_occurrence
        if path == "/model-predictions/runs/import":
            if should_fail:
                return fail_status, {"detail": "import failed"}, response_correlation
            events.append("model.prediction_run.imported_for_review")
            return 201, run.copy(), response_correlation
        if path.endswith("/review"):
            if should_fail:
                return fail_status, {"detail": "review failed"}, response_correlation
            run.update(
                review_status="reviewed",
                reviewed_by=11,
                reviewed_at="now",
                usage_approved=None,
            )
            events.append("model.prediction_run.reviewed")
            return 200, run.copy(), response_correlation
        if path.endswith("/usage"):
            if should_fail:
                return fail_status, {"detail": "usage failed"}, response_correlation
            run["usage_approved"] = body["approved"]
            run["usage_decided_by"] = 12
            run["usage_note"] = body["note"]
            if body["approved"]:
                run["model_author"] = body["model_author"]
                events.append("model.prediction_run.usage_approved")
            else:
                events.append("model.prediction_run.usage_revoked")
            return 200, run.copy(), response_correlation
        if path == "/governance/reconstruct/" + correlation_id:
            if should_fail:
                return (
                    fail_status,
                    {"detail": "reconstruction failed"},
                    response_correlation,
                )
            return (
                200,
                {
                    "correlation_id": correlation_id,
                    "reconstructed_in_seconds": 0.01,
                    "audit_events": [{"event_type": event} for event in events],
                },
                response_correlation,
            )
        if path == "/decisions/next-best-actions/evaluate":
            phase = (
                "before review"
                if run["review_status"] == "pending_review"
                else "after grant" if run["usage_approved"] is True else "after revoke"
            )
            if (
                path == fail_path
                and phase == fail_phase
                and failure_count == fail_occurrence
            ):
                return (
                    fail_status,
                    {"detail": "evaluation failed"},
                    response_correlation,
                )
            key = next(
                key
                for key, item in CUSTOMERS.items()
                if item["customer_id"] == body["customer_id"]
            )
            state = (
                "SCORE_PRESENT_NOT_APPROVED"
                if key == "A" and phase == "before review"
                else (
                    "SCORE_MISSING"
                    if key == "C"
                    else (
                        "SCORE_READY"
                        if key == "A" and phase == "after grant"
                        else "SCORE_PRESENT_NOT_APPROVED"
                    )
                )
            )
            events.append("nba.engine_evaluated")
            return (
                201,
                {"score_state": state, "expected_value": None},
                response_correlation,
            )
        raise AssertionError(f"Unexpected request: {method} {path}")

    return call, calls


CUSTOMERS = {
    "A": {"golden_id": "golden-A", "customer_id": 1},
    "B": {"golden_id": "golden-B", "customer_id": 2},
    "C": {"golden_id": "golden-C", "customer_id": 3},
}
TOKENS = {
    "author": "secret-author",
    "reviewer": "secret-reviewer",
    "decider": "secret-decider",
}


def test_import_failure_skips_all_dependent_actions():
    call, calls = fake_demo_call(fail_path="/model-predictions/runs/import")
    result = run_demo(call, TOKENS, CUSTOMERS)
    names = {item["name"]: item for item in result["steps"]}
    assert result["status"] == "BLOCKED"
    assert result["run_id"] is None
    assert names["Independent review"]["validation"] == "SKIPPED"
    assert names["Grant usage permission"]["validation"] == "SKIPPED"
    assert not any(
        path.endswith("/review") or path.endswith("/usage") for _, path, *_ in calls
    )
    assert "secret-author" not in json.dumps(result)


def test_review_failure_prevents_grant_and_later_permission_actions():
    call, calls = fake_demo_call(fail_path="/model-predictions/runs/71/review")
    result = run_demo(call, TOKENS, CUSTOMERS)
    names = {item["name"]: item for item in result["steps"]}
    assert result["status"] == "BLOCKED"
    assert names["Grant usage permission"]["validation"] == "SKIPPED"
    assert names["Revoke usage permission"]["validation"] == "SKIPPED"
    assert not any(path.endswith("/usage") for _, path, *_ in calls)


def test_grant_failure_skips_permission_dependent_evaluations():
    call, calls = fake_demo_call(fail_path="/model-predictions/runs/71/usage")
    result = run_demo(call, TOKENS, CUSTOMERS)
    names = {item["name"]: item for item in result["steps"]}
    assert result["status"] == "BLOCKED"
    assert names["NBA evaluation after grant — A"]["validation"] == "SKIPPED"
    assert names["Revoke usage permission"]["validation"] == "SKIPPED"
    evaluate_path = "/decisions/next-best-actions/evaluate"
    assert sum(path == evaluate_path for _, path, *_ in calls) == 3


def test_evaluation_failure_is_recorded_and_revocation_still_runs():
    call, calls = fake_demo_call(
        fail_path="/decisions/next-best-actions/evaluate",
        fail_phase="after grant",
        fail_occurrence=4,
    )
    result = run_demo(call, TOKENS, CUSTOMERS)
    names = {item["name"]: item for item in result["steps"]}
    assert result["status"] == "COMPLETED_WITH_ISSUES"
    assert names["NBA evaluation after grant — A"]["http_outcome"] == "HTTP_ERROR"
    assert names["Revoke usage permission"]["validation"] == "MATCH"
    assert names["NBA evaluation after revoke — A"]["validation"] == "MATCH"


def test_revocation_failure_skips_reevaluation_and_reconstruction():
    call, calls = fake_demo_call(
        fail_path="/model-predictions/runs/71/usage", fail_occurrence=2
    )
    result = run_demo(call, TOKENS, CUSTOMERS)
    names = {item["name"]: item for item in result["steps"]}
    assert result["status"] == "BLOCKED"
    assert names["Revoke usage permission"]["http_outcome"] == "HTTP_ERROR"
    assert names["NBA evaluation after revoke — A"]["validation"] == "SKIPPED"
    assert names["Audit reconstruction"]["validation"] == "SKIPPED"
    evaluate_path = "/decisions/next-best-actions/evaluate"
    assert sum(path == evaluate_path for _, path, *_ in calls) == 6


def test_reevaluation_failure_is_recorded_and_reconstruction_still_runs():
    call, _ = fake_demo_call(
        fail_path="/decisions/next-best-actions/evaluate",
        fail_phase="after revoke",
        fail_occurrence=7,
    )
    result = run_demo(call, TOKENS, CUSTOMERS)
    names = {item["name"]: item for item in result["steps"]}
    assert result["status"] == "COMPLETED_WITH_ISSUES"
    assert names["NBA evaluation after revoke — A"]["http_outcome"] == "HTTP_ERROR"
    assert names["Audit reconstruction"]["http_status"] == 200


def test_exception_is_recorded_and_dependent_grant_is_skipped():
    call, _ = fake_demo_call(raise_path="/model-predictions/runs/71/review")
    result = run_demo(call, TOKENS, CUSTOMERS)
    names = {item["name"]: item for item in result["steps"]}
    assert result["status"] == "BLOCKED"
    assert names["Independent review"]["http_outcome"] == "EXCEPTION"
    assert names["Grant usage permission"]["validation"] == "SKIPPED"


def test_response_correlation_mismatch_is_recorded_as_issue():
    call, _ = fake_demo_call(mismatch_correlation=True)
    result = run_demo(call, TOKENS, CUSTOMERS)
    assert result["status"] == "COMPLETED_WITH_ISSUES"
    assert result["correlation_id"].startswith("jalan-b-")
    assert all(step["correlation_status"] == "MISMATCH" for step in result["steps"])


def test_missing_response_correlation_is_not_claimed_as_a_complete_trace():
    call, _ = fake_demo_call(missing_correlation=True)
    result = run_demo(call, TOKENS, CUSTOMERS)
    assert result["status"] == "COMPLETED_WITH_ISSUES"
    assert all(step["correlation_status"] == "MISSING" for step in result["steps"])
