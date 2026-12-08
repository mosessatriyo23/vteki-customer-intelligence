"""Deterministic minimal test-data seeder for CI Schemathesis runs ONLY.

Creates isolated synthetic fixtures (Customer, Approved GoldenCustomer + snapshots,
IdentityReview, ModelPredictionRun by a separate analyst, NBADecision, and Campaigns
in Draft/PendingApproval/Approved states) so Schemathesis coverage and stateful
phases can exercise detail and transition endpoints instead of hitting empty 404s.

NEVER run against Production or real customer CSV files.
"""

from __future__ import annotations

import hashlib
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

_REPO_ROOT = str(Path(__file__).resolve().parents[1])
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

from sqlalchemy import select  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from api.database import SessionLocal  # noqa: E402
from api.models import (  # noqa: E402
    Campaign,
    Customer,
    GoldenCustomer,
    IdentityReview,
    IngestionBatch,
    ModelPredictionRecord,
    ModelPredictionRun,
    NBADecision,
    ProfileSnapshot,
    RegistryVersion,
    RFMLifecycleSnapshot,
    Role,
    SourceIdentityMapping,
    User,
)
from api.security import hash_password  # noqa: E402

GOLDEN_ID = "00000000-0000-4000-8000-000000000101"
SOURCE_BATCH = "ci-schemathesis-batch-1"
REGISTRY_VERSION = "ci-schemathesis-reg-v1"
CUSTOMER_CODE = "CI-ST-CUST-001"


def seed_schemathesis_fixtures(db: Session) -> dict[str, object]:
    """Idempotently seed minimal deterministic records for Schemathesis testing."""
    if os.getenv("APP_ENV", "").strip().lower() == "production":
        raise RuntimeError("Refusing to seed Schemathesis fixtures in production.")

    now = datetime.now(timezone.utc)

    roles_by_name: dict[str, Role] = {}
    for name in ("admin", "analyst", "operator", "campaign_manager"):
        role = db.scalar(select(Role).where(Role.name == name))
        if role is None:
            role = Role(name=name)
            db.add(role)
            db.flush()
        roles_by_name[name] = role

    analyst = db.scalar(select(User).where(User.email == "ci.st.analyst@example.com"))
    if analyst is None:
        analyst = User(
            email="ci.st.analyst@example.com",
            password_hash=hash_password("CI-Only-ST-Analyst-123!"),
            is_active=True,
        )
        analyst.roles.append(roles_by_name["analyst"])
        db.add(analyst)
        db.flush()

    if db.get(IngestionBatch, SOURCE_BATCH) is None:
        db.add(
            IngestionBatch(
                batch_id=SOURCE_BATCH,
                schema_version="ci-schemathesis-v1",
                as_of_date=now.date(),
                manifest_payload={"purpose": "ci_schemathesis_fixture"},
                table_checksums={},
                status="PUBLISHED",
                row_counts={},
                loaded_at=now,
            )
        )
        db.flush()

    if db.get(RegistryVersion, REGISTRY_VERSION) is None:
        db.add(
            RegistryVersion(
                version_tag=REGISTRY_VERSION,
                algorithm="deterministic_v1",
            )
        )
    if db.get(GoldenCustomer, GOLDEN_ID) is None:
        db.add(
            GoldenCustomer(
                golden_customer_id=GOLDEN_ID,
                first_source_batch_id=SOURCE_BATCH,
                anchor_source_id=CUSTOMER_CODE,
                status="APPROVED",
            )
        )
    db.flush()

    existing_mapping = db.scalar(
        select(SourceIdentityMapping).where(
            SourceIdentityMapping.source_customer_id == CUSTOMER_CODE,
            SourceIdentityMapping.golden_customer_id == GOLDEN_ID,
        )
    )
    if existing_mapping is None:
        db.add(
            SourceIdentityMapping(
                source_customer_id=CUSTOMER_CODE,
                golden_customer_id=GOLDEN_ID,
                registry_version=REGISTRY_VERSION,
                source_batch_id=SOURCE_BATCH,
                assignment_type="EXACT",
            )
        )

    existing_profile = db.scalar(
        select(ProfileSnapshot).where(
            ProfileSnapshot.golden_customer_id == GOLDEN_ID,
            ProfileSnapshot.source_batch_id == SOURCE_BATCH,
        )
    )
    if existing_profile is None:
        db.add(
            ProfileSnapshot(
                golden_customer_id=GOLDEN_ID,
                cutoff_at=now,
                generated_at=now,
                identity_registry_version=REGISTRY_VERSION,
                rule_version="c360-ci-v1",
                source_batch_id=SOURCE_BATCH,
                identity_status="APPROVED",
                first_join_date=now.date(),
                source_identity_count=1,
                transaction_count=3,
                retained_revenue=1_500_000,
                visit_count=3,
                renewal_count=1,
            )
        )

    existing_rfm = db.scalar(
        select(RFMLifecycleSnapshot).where(
            RFMLifecycleSnapshot.golden_customer_id == GOLDEN_ID,
            RFMLifecycleSnapshot.source_batch_id == SOURCE_BATCH,
        )
    )
    if existing_rfm is None:
        db.add(
            RFMLifecycleSnapshot(
                golden_customer_id=GOLDEN_ID,
                cutoff_at=now,
                generated_at=now,
                identity_registry_version=REGISTRY_VERSION,
                rule_version="rfm-ci-v1",
                source_batch_id=SOURCE_BATCH,
                identity_status="APPROVED",
                lifecycle="ACTIVE",
                rfm_code="444",
                recency_days=14,
                frequency=3,
                monetary=1_500_000,
                r_score=4,
                f_score=4,
                m_score=4,
                tenure_days=120,
                transactions_60d=1,
                transactions_90d=2,
                revenue_90d=1_000_000,
            )
        )

    customer = db.scalar(
        select(Customer).where(Customer.customer_code == CUSTOMER_CODE)
    )
    if customer is None:
        customer = Customer(
            customer_code=CUSTOMER_CODE,
            full_name="CI Schemathesis Customer",
            email="ci.st.customer@example.com",
            segment="ACTIVE",
            golden_customer_id=GOLDEN_ID,
            is_demo=False,
        )
        db.add(customer)
        db.flush()

    review = db.scalar(
        select(IdentityReview).where(IdentityReview.subject_reference == CUSTOMER_CODE)
    )
    if review is None:
        review = IdentityReview(
            correlation_id="ci-st-review-corr-1",
            customer_code=CUSTOMER_CODE,
            full_name="CI Schemathesis Customer",
            flagged_reason="CI Schemathesis deterministic review fixture",
            match_confidence=0.81,
            subject_reference=CUSTOMER_CODE,
            candidate_references=["CI-ST-DUP-002"],
            confidence=0.81,
            status="pending",
        )
        db.add(review)
        db.flush()

    run = db.scalar(
        select(ModelPredictionRun).where(
            ModelPredictionRun.model_version == "ci-st-churn-v1"
        )
    )
    if run is None:
        row_payload = {
            "customer_id": GOLDEN_ID,
            "cutoff_at": now.isoformat(),
            "score": 0.65,
            "band": "HIGH",
            "model_version": "ci-st-churn-v1",
            "feature_set_version": "ci-st-feat-v1",
            "label_version": "ci-st-label-v1",
            "contract_status": "CONTRACT_COMPLIANT",
            "serving_ready": False,
            "approved": False,
        }
        canonical = (json.dumps(row_payload, sort_keys=True) + "\n").encode("utf-8")
        sha = hashlib.sha256(canonical).hexdigest()
        run = ModelPredictionRun(
            model_version="ci-st-churn-v1",
            feature_set_version="ci-st-feat-v1",
            label_version="ci-st-label-v1",
            prediction_type="CHURN",
            producer_version="ci-st-producer-v1",
            manifest_hash=sha,
            record_count=1,
            review_status="pending_review",
            manifest={
                "model_version": "ci-st-churn-v1",
                "development_only": True,
                "serving_ready": False,
                "approved": False,
                "output_sha256": {"records.jsonl": sha},
            },
            submitted_by=analyst.id,
        )
        db.add(run)
        db.flush()
        db.add(
            ModelPredictionRecord(
                run_id=run.id,
                customer_id=GOLDEN_ID,
                cutoff_at=now,
                score=0.65,
                band="HIGH",
                reason_codes=["PURCHASE_FREQUENCY_90D"],
                record_fingerprint=sha,
                contract_status="CONTRACT_COMPLIANT",
                source_record=row_payload,
            )
        )

    decision = db.scalar(
        select(NBADecision).where(NBADecision.customer_id == customer.id)
    )
    if decision is None:
        decision = NBADecision(
            customer_id=customer.id,
            recommended_action="RETENTION_OUTREACH",
            rationale={"serving_ready": False, "is_simulated": True},
            status="proposed",
        )
        db.add(decision)
        db.flush()

    campaign_ids: dict[str, int] = {}
    for status_name in ("Draft", "PendingApproval", "Approved"):
        cname = f"CI Schemathesis {status_name} Campaign"
        camp = db.scalar(select(Campaign).where(Campaign.name == cname))
        if camp is None:
            camp = Campaign(
                name=cname,
                target_segment="ACTIVE",
                channel="email_sim",
                ab_test_ratio=50,
                message_draft="CI Schemathesis simulated campaign draft.",
                status=status_name,
                created_by=analyst.id,
                approved_by=analyst.id if status_name == "Approved" else None,
                approved_at=now if status_name == "Approved" else None,
            )
            db.add(camp)
            db.flush()
        campaign_ids[status_name] = camp.id

    db.commit()
    return {
        "golden_customer_id": GOLDEN_ID,
        "customer_id": customer.id,
        "identity_review_id": review.id,
        "prediction_run_id": run.id,
        "nba_decision_id": decision.id,
        "campaign_ids": campaign_ids,
    }


def main() -> None:
    with SessionLocal() as db:
        result = seed_schemathesis_fixtures(db)
    print(f"Seeded CI Schemathesis fixtures: {json.dumps(result)}")


if __name__ == "__main__":
    main()
