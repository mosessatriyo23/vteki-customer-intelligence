"""Prediction lookup must not turn development or malformed rows into serving scores."""

from datetime import datetime, timezone

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from api.database import SQLITE_SCHEMA_TRANSLATE_MAP, Base
from api.decision_inputs import (
    load_approved_customer_golden_refs,
    load_serving_score_row,
)
from api.models import (
    Customer,
    GoldenCustomer,
    ModelPredictionRecord,
    ModelPredictionRun,
    RegistryVersion,
    SourceIdentityMapping,
)
from services.decision.nba.serving import (
    SCORE_CONTRACT_NOT_SERVING,
    SCORE_STATE_MISSING,
    SCORE_STATE_PRESENT_NOT_APPROVED,
    SCORE_USAGE_NOT_APPROVED,
    lookup_scores,
)


@pytest.fixture
def db():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    ).execution_options(schema_translate_map=SQLITE_SCHEMA_TRANSLATE_MAP)
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        yield session
    engine.dispose()


def add_prediction(
    db: Session,
    cutoff: str,
    *,
    prediction_type: str = "CHURN",
    contract_status: str = "CONTRACT_COMPLIANT",
    review_status: str = "reviewed",
    customer_id: str = "customer-1",
    score: float = 0.6,
) -> None:
    run = ModelPredictionRun(
        model_version=cutoff,
        feature_set_version="features-v1",
        label_version="labels-v1",
        prediction_type=prediction_type,
        producer_version="producer-v1",
        manifest_hash="hash",
        record_count=1,
        review_status=review_status,
        manifest={},
        submitted_by=1,
        reviewed_by=2,
        imported_at=datetime(2026, 11, 1, tzinfo=timezone.utc),
    )
    db.add(run)
    db.flush()
    db.add(
        ModelPredictionRecord(
            run_id=run.id,
            customer_id=customer_id,
            cutoff_at=cutoff,
            score=score,
            band="HIGH",
            contract_status=contract_status,
            reason_codes=[{"code": "RECENCY"}],
            record_fingerprint="fingerprint",
            source_record={},
        )
    )
    db.flush()


def test_only_exact_approved_golden_mapping_is_returned(db: Session):
    db.add(RegistryVersion(version_tag="registry-v1", algorithm="exact"))
    db.add(
        GoldenCustomer(
            golden_customer_id="golden-approved",
            first_source_batch_id="batch-1",
            anchor_source_id="source-001",
            status="APPROVED",
        )
    )
    db.add(
        GoldenCustomer(
            golden_customer_id="golden-pending",
            first_source_batch_id="batch-1",
            anchor_source_id="source-002",
            status="PROVISIONAL",
        )
    )
    db.add(
        GoldenCustomer(
            golden_customer_id="golden-mismatch",
            first_source_batch_id="batch-1",
            anchor_source_id="source-other",
            status="APPROVED",
        )
    )
    db.flush()
    approved_customer = Customer(
        customer_code="source-001",
        full_name="Approved Customer",
        email="approved@example.com",
        segment="Test",
        is_demo=False,
        golden_customer_id="golden-approved",
    )
    pending_customer = Customer(
        customer_code="source-002",
        full_name="Pending Customer",
        email="pending@example.com",
        segment="Test",
        is_demo=False,
        golden_customer_id="golden-pending",
    )
    mismatched_customer = Customer(
        customer_code="source-other",
        full_name="Mismatched Customer",
        email="mismatch@example.com",
        segment="Test",
        is_demo=False,
        golden_customer_id="golden-mismatch",
    )
    db.add_all([approved_customer, pending_customer, mismatched_customer])
    db.flush()
    db.add_all(
        [
            SourceIdentityMapping(
                source_customer_id="source-001",
                golden_customer_id="golden-approved",
                registry_version="registry-v1",
                source_batch_id="batch-1",
                assignment_type="EXACT",
            ),
            SourceIdentityMapping(
                source_customer_id="source-002",
                golden_customer_id="golden-pending",
                registry_version="registry-v1",
                source_batch_id="batch-1",
                assignment_type="EXACT",
            ),
            SourceIdentityMapping(
                source_customer_id="source-real",
                golden_customer_id="golden-mismatch",
                registry_version="registry-v1",
                source_batch_id="batch-1",
                assignment_type="EXACT",
            ),
        ]
    )
    db.flush()

    refs = load_approved_customer_golden_refs(
        db, [approved_customer, pending_customer, mismatched_customer]
    )

    assert refs == {approved_customer.id: "golden-approved"}


def test_only_churn_predictions_are_considered(db: Session):
    add_prediction(db, "2026-11-02T00:00:00+00:00", prediction_type="PROPENSITY")
    add_prediction(db, "2026-11-01T00:00:00+00:00")

    row = load_serving_score_row(db, "customer-1")

    assert row is not None
    assert row["score_generated_at"] == "2026-11-01T00:00:00+00:00"
    assert row["usage_approved"] is None


def test_cutoffs_are_ordered_by_instant_not_text(db: Session):
    add_prediction(db, "2026-11-01T00:00:00+00:00")
    add_prediction(db, "2026-10-31T23:30:00-01:00")

    row = load_serving_score_row(db, "customer-1")

    assert row is not None
    assert row["score_generated_at"] == "2026-10-31T23:30:00-01:00"


@pytest.mark.parametrize("invalid_cutoff", ["not-a-date", "2026-11-03T00:00:00"])
def test_invalid_cutoff_fails_closed_instead_of_using_older_row(
    db: Session, invalid_cutoff: str
):
    add_prediction(db, "2026-11-01T00:00:00+00:00")
    add_prediction(db, invalid_cutoff)

    assert load_serving_score_row(db, "customer-1") is None


@pytest.mark.parametrize("status", ["SCHEMA_PARTIAL", "INVALID_SCORE"])
def test_newer_noncompliant_row_does_not_fall_back_to_older_reviewed_row(
    db: Session, status: str
):
    add_prediction(db, "2026-11-01T00:00:00+00:00", score=0.1)
    add_prediction(db, "2026-11-02T00:00:00+00:00", contract_status=status, score=0.9)

    row = load_serving_score_row(db, "customer-1")

    # The newest row is surfaced (so the UI says "present, not approved"), but it
    # carries its non-serving status; the older clean row is never used instead.
    assert row is not None
    assert row["contract_status"] == status
    assert row["churn_score"] == 0.9
    lookup = lookup_scores(row, customer_id="customer-1")
    assert lookup.unavailable_reason == SCORE_CONTRACT_NOT_SERVING
    assert lookup.state == SCORE_STATE_PRESENT_NOT_APPROVED
    assert lookup.ai_scores is None


@pytest.mark.parametrize("stored", ["unknown", "", "VALID"])
def test_legacy_unrecognized_status_is_never_served(db: Session, stored: str):
    # Rows imported before the importer required a status were stored as
    # "unknown"; approving their run must not make them serving-ready.
    add_prediction(db, "2026-11-01T00:00:00+00:00", contract_status=stored)

    row = load_serving_score_row(db, "customer-1")

    assert row is not None
    assert row["contract_status"] == "SCHEMA_PARTIAL"
    row["usage_approved"] = True
    lookup = lookup_scores(row, customer_id="customer-1")
    assert lookup.unavailable_reason == SCORE_CONTRACT_NOT_SERVING
    assert lookup.ai_scores is None


def test_noncompliant_churn_does_not_select_other_prediction_type(db: Session):
    add_prediction(db, "2026-11-02T00:00:00+00:00", prediction_type="PROPENSITY")
    add_prediction(db, "2026-11-01T00:00:00+00:00", contract_status="SCHEMA_PARTIAL")

    row = load_serving_score_row(db, "customer-1")

    assert row is not None
    assert row["contract_status"] == "SCHEMA_PARTIAL"
    assert row["score_generated_at"] == "2026-11-01T00:00:00+00:00"


def test_no_churn_row_is_still_missing(db: Session):
    add_prediction(db, "2026-11-02T00:00:00+00:00", prediction_type="PROPENSITY")

    row = load_serving_score_row(db, "customer-1")

    assert row is None
    assert lookup_scores(row, customer_id="customer-1").state == SCORE_STATE_MISSING


def test_pending_review_import_is_present_but_never_usable(db: Session):
    add_prediction(db, "2026-11-01T00:00:00+00:00", review_status="pending_review")

    row = load_serving_score_row(db, "customer-1")
    lookup = lookup_scores(row, customer_id="customer-1")

    assert row["usage_approved"] is None
    assert lookup.state == SCORE_STATE_PRESENT_NOT_APPROVED
    assert lookup.usable is False


def test_explicit_run_approval_and_revocation_reach_loader(db: Session):
    add_prediction(db, "2026-11-01T00:00:00+00:00")
    run = db.query(ModelPredictionRun).one()
    run.model_author = 1
    run.usage_approved = True
    run.usage_decided_by = 3
    run.usage_decided_at = datetime(2026, 11, 2, tzinfo=timezone.utc)
    db.flush()

    approved = load_serving_score_row(db, "customer-1")
    assert approved["usage_approved"] is True
    assert approved["model_author"] == 1
    assert approved["usage_decided_by"] == 3
    # This fixture has deliberately incomplete score components: approval alone
    # must never manufacture the missing CLV/propensity/lifecycle inputs.
    assert lookup_scores(approved, customer_id="customer-1").usable is False

    run.usage_approved = False
    db.flush()
    revoked = load_serving_score_row(db, "customer-1")
    assert revoked["usage_approved"] is False
    assert lookup_scores(revoked, customer_id="customer-1").usable is False


def test_reviewed_compliant_row_still_waits_for_usage_approval(db: Session):
    add_prediction(db, "2026-11-01T00:00:00+00:00")

    lookup = lookup_scores(
        load_serving_score_row(db, "customer-1"), customer_id="customer-1"
    )

    assert lookup.unavailable_reason == SCORE_USAGE_NOT_APPROVED
    assert lookup.state == SCORE_STATE_PRESENT_NOT_APPROVED


def test_equal_instant_tie_break_prefers_later_imported_at_over_higher_id(
    db: Session,
):
    # Same instant, written as UTC and as an equivalent +07:00 offset.
    add_prediction(db, "2026-11-01T00:00:00+00:00", score=0.1)
    first_run = db.query(ModelPredictionRun).one()
    add_prediction(db, "2026-11-01T07:00:00+07:00", score=0.9)
    # The first row has the LOWER record id but the LATER import time.
    first_run.imported_at = datetime(2026, 11, 2, tzinfo=timezone.utc)
    db.flush()

    row = load_serving_score_row(db, "customer-1")

    assert row is not None
    assert row["churn_score"] == 0.1


def test_equal_instant_and_imported_at_tie_break_prefers_higher_record_id(
    db: Session,
):
    same_imported_at = datetime(2026, 11, 1, tzinfo=timezone.utc)
    add_prediction(db, "2026-11-01T00:00:00+00:00", score=0.1)
    for run in db.query(ModelPredictionRun).all():
        run.imported_at = same_imported_at
    db.flush()
    add_prediction(db, "2026-11-01T07:00:00+07:00", score=0.9)
    for run in db.query(ModelPredictionRun).all():
        run.imported_at = same_imported_at
    db.flush()

    row = load_serving_score_row(db, "customer-1")

    # Both rows share the same instant and imported_at; the higher record id
    # (the one added last) must win the tie-break deterministically.
    assert row is not None
    assert row["churn_score"] == 0.9


def test_d4_missing_golden_id_never_falls_back_to_customer_code(db: Session):
    """D4 regression: Customer.customer_code must never be used as a score lookup key."""
    unlinked = Customer(
        customer_code="CUST-CODE-ONLY",
        full_name="Unlinked Customer",
        email="unlinked@example.com",
        segment="Test",
        is_demo=False,
        golden_customer_id=None,
    )
    demo_customer = Customer(
        customer_code="DEMO-001",
        full_name="Demo Customer",
        email="demo@example.com",
        segment="Test",
        is_demo=True,
        golden_customer_id="golden-demo",
    )
    db.add(RegistryVersion(version_tag="registry-v1", algorithm="exact"))
    db.add(
        GoldenCustomer(
            golden_customer_id="golden-no-mapping",
            first_source_batch_id="batch-1",
            anchor_source_id="CUST-NO-MAP",
            status="APPROVED",
        )
    )
    db.add(
        GoldenCustomer(
            golden_customer_id="golden-demo",
            first_source_batch_id="batch-1",
            anchor_source_id="DEMO-001",
            status="APPROVED",
        )
    )
    no_mapping = Customer(
        customer_code="CUST-NO-MAP",
        full_name="Missing Source Mapping",
        email="nomap@example.com",
        segment="Test",
        is_demo=False,
        golden_customer_id="golden-no-mapping",
    )
    db.add_all([unlinked, demo_customer, no_mapping])
    db.flush()
    db.add(
        SourceIdentityMapping(
            source_customer_id="DEMO-001",
            golden_customer_id="golden-demo",
            registry_version="registry-v1",
            source_batch_id="batch-1",
            assignment_type="EXACT",
        )
    )
    # Even if a prediction record was stored under customer_code, it must not resolve.
    add_prediction(db, "2026-11-01T00:00:00+00:00", customer_id="CUST-CODE-ONLY")

    refs = load_approved_customer_golden_refs(db, [unlinked, demo_customer, no_mapping])

    assert refs == {}


def test_d4_api_evaluate_rejects_unmapped_customer_with_409():
    """API /decisions/next-best-actions/evaluate fails closed when D4 mapping is absent."""
    import os

    os.environ["JWT_SECRET"] = "test-only-secret-that-is-long-enough-for-hmac"
    os.environ["DATABASE_URL"] = "sqlite://"

    from fastapi.testclient import TestClient
    from sqlalchemy.orm import sessionmaker

    from api.database import get_db
    from api.main import app
    from api.models import Role, User
    from api.security import hash_password

    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    ).execution_options(schema_translate_map=SQLITE_SCHEMA_TRANSLATE_MAP)
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    with factory.begin() as session:
        admin = Role(name="admin")
        session.add(admin)
        session.flush()
        session.add(
            User(
                email="d4-admin@example.com",
                password_hash=hash_password("correct-horse-battery"),
                roles=[admin],
            )
        )
        customer = Customer(
            customer_code="D4-UNMAPPED",
            full_name="Unmapped API Customer",
            email="d4-unmapped@example.com",
            segment="Test",
            is_demo=False,
            golden_customer_id=None,
        )
        session.add(customer)
        session.flush()
        customer_id = customer.id

    def override_db():
        with factory() as session:
            yield session

    app.dependency_overrides[get_db] = override_db
    app.state.audit_session_factory = factory
    try:
        with TestClient(app) as client:
            login = client.post(
                "/auth/login",
                json={
                    "email": "d4-admin@example.com",
                    "password": "correct-horse-battery",
                },
            )
            assert login.status_code == 200
            headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
            response = client.post(
                "/decisions/next-best-actions/evaluate",
                json={"customer_id": customer_id},
                headers=headers,
            )
            assert response.status_code == 409
            assert (
                "exact, approved Golden Customer mapping" in response.json()["detail"]
            )
    finally:
        app.dependency_overrides.clear()
        del app.state.audit_session_factory
        engine.dispose()
