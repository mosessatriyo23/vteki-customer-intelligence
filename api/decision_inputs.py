"""Database adapters for the pure NBA decision services."""

from datetime import datetime, timezone
from typing import Any, Iterable, Mapping

from sqlalchemy import and_, select
from sqlalchemy.orm import Session

from api.models import (
    CampaignContactHistory,
    Customer,
    GoldenCustomer,
    ModelPredictionRecord,
    ModelPredictionRun,
    SourceIdentityMapping,
)
from api.synthetic_feed import SIMULATED_LABEL, synthetic_feed_enabled
from services.data.ingestion.source_tables import SOURCE_TABLES
from services.data.models.prediction_review import CONTRACT_STATUSES
from services.data.safety_adapters import consent_to_k10
from services.decision.policy.fatigue import ContactRecord

CHURN_PREDICTION_TYPE = "CHURN"


def load_approved_customer_golden_refs(
    db: Session, customers: Iterable[Customer]
) -> dict[int, str]:
    """Return only exact, currently approved app-customer to Golden ID mappings.

    Customer.customer_code is used solely to verify the exact source identity
    mapping; it is never returned as a score lookup key.
    """
    customer_rows = list(customers)
    if not customer_rows:
        return {}

    customer_ids = [customer.id for customer in customer_rows]
    rows = (
        db.query(Customer.id, Customer.golden_customer_id)
        .join(
            GoldenCustomer,
            GoldenCustomer.golden_customer_id == Customer.golden_customer_id,
        )
        .join(
            SourceIdentityMapping,
            and_(
                SourceIdentityMapping.source_customer_id == Customer.customer_code,
                SourceIdentityMapping.golden_customer_id == Customer.golden_customer_id,
            ),
        )
        .filter(
            Customer.id.in_(customer_ids),
            Customer.is_demo.is_(False),
            GoldenCustomer.status == "APPROVED",
        )
        .all()
    )
    return {int(customer_id): str(golden_id) for customer_id, golden_id in rows}


def _aware_instant(value: object) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.utcoffset() is not None else None


def load_serving_score_row(db: Session, customer_ref: str) -> dict[str, Any] | None:
    """Return the latest stored prediction row for the exact customer identity.

    The service applies the independent-review and completeness gates. Missing
    score fields remain ``None`` so an incomplete Moses contract fails closed.
    """
    # cutoff_at is stored as text, so SQL cannot order it chronologically. Load
    # only this customer's CHURN history (small, indexed by customer_id) and
    # order by the parsed instant here.
    candidates = (
        db.query(ModelPredictionRecord, ModelPredictionRun)
        .join(ModelPredictionRun, ModelPredictionRun.id == ModelPredictionRecord.run_id)
        .filter(
            ModelPredictionRecord.customer_id == customer_ref,
            ModelPredictionRun.prediction_type == CHURN_PREDICTION_TYPE,
        )
        .all()
    )
    keyed: list[tuple[tuple[datetime, datetime, int], Any, Any]] = []
    for record, run in candidates:
        cutoff = _aware_instant(record.cutoff_at)
        if cutoff is None:
            # An unorderable row could be the newest one; never score around it.
            return None
        imported = run.imported_at
        if imported.tzinfo is None:
            imported = imported.replace(tzinfo=timezone.utc)
        keyed.append(((cutoff, imported, record.id), record, run))
    if not keyed:
        return None

    _, record, run = max(keyed, key=lambda item: item[0])
    # The newest record decides; an older clean run must not hide it. A
    # non-serving newest row is returned WITH its contract_status so the pure
    # service rejects it as "present, not approved" instead of "missing".
    source = record.source_record if isinstance(record.source_record, dict) else {}
    raw_reasons = record.reason_codes if isinstance(record.reason_codes, list) else []
    reason_codes = [
        item.get("code") if isinstance(item, dict) else item for item in raw_reasons
    ]
    return {
        "customer_id": record.customer_id,
        "churn_score": record.score,
        "churn_risk_band": record.band,
        "propensity_purchase": source.get("propensity_purchase"),
        "propensity_renew": source.get("propensity_renew"),
        "clv_amount": source.get("clv_amount"),
        "clv_tier": source.get("clv_tier"),
        "lifecycle_stage": source.get("lifecycle_stage"),
        # Christ's contract derives score age from the prediction cutoff, never
        # from import time (which could incorrectly renew an old score).
        "score_generated_at": record.cutoff_at,
        "reason_codes": reason_codes,
        # Rows stored before the importer enforced a status ("unknown") must not
        # become serving-ready once their run is approved.
        "contract_status": (
            record.contract_status
            if record.contract_status in CONTRACT_STATUSES
            else "SCHEMA_PARTIAL"
        ),
        "model_version": run.model_version,
        "review_status": run.review_status,
        "reviewed_by": run.reviewed_by,
        "submitted_by": run.submitted_by,
        # Explicit admin decision, separate from review. Imports default to NULL;
        # author identity comes from the trusted decision, never the manifest.
        "usage_approved": run.usage_approved,
        "usage_decided_by": run.usage_decided_by,
        "usage_decided_at": run.usage_decided_at,
        "model_author": run.model_author,
        "score_explanation": source.get("score_explanation"),
    }


def load_contact_history(
    db: Session, *, customer_db_id: int, customer_ref: str
) -> list[ContactRecord]:
    """Load persisted campaign contacts for the exact application customer."""
    rows = (
        db.query(CampaignContactHistory)
        .filter(CampaignContactHistory.customer_id == customer_db_id)
        .order_by(CampaignContactHistory.sent_at.asc(), CampaignContactHistory.id.asc())
        .all()
    )
    return [
        ContactRecord(
            customer_id=customer_ref,
            action_id=row.action_id,
            channel=row.channel,
            sent_at=row.sent_at,
            is_commercial=row.is_commercial,
        )
        for row in rows
    ]


# Demo-only global consent assumption (CR Christ, Iterasi 1). Used ONLY when the
# synthetic feed gate is open; channel rows still decide each channel.
DEMO_GLOBAL_CONSENT_STATUS = "OPT_IN"


def _json_safe_row(row: Mapping[str, Any]) -> dict[str, Any]:
    """Adapter K-10 parses ISO-8601 strings with an offset; SQLite returns naive datetimes."""
    safe: dict[str, Any] = {}
    for key, value in row.items():
        if isinstance(value, datetime):
            aware = (
                value
                if value.tzinfo is not None
                else value.replace(tzinfo=timezone.utc)
            )
            safe[key] = aware.isoformat()
        else:
            safe[key] = value
    return safe


def load_customer_consent_doc(
    db: Session,
    *,
    golden_ref: str,
    cutoff: datetime | None = None,
    env: Mapping[str, str] | None = None,
) -> dict[str, Any] | None:
    """Return a K-10 consent document from the synthetic demo feed, or None.

    None (fail-closed) when: the gate is closed, no exact approved source mapping
    exists, the feed has no rows for the customer, or the rows fail adapter checks.
    """
    if not synthetic_feed_enabled(env):
        return None
    effective_cutoff = cutoff or datetime.now(timezone.utc)
    source_ids = sorted(
        {
            str(source_id)
            for source_id in db.execute(
                select(SourceIdentityMapping.source_customer_id).where(
                    SourceIdentityMapping.golden_customer_id == golden_ref
                )
            ).scalars()
        }
    )
    if not source_ids:
        return None
    consent = SOURCE_TABLES["consent_events"]
    rows = [
        _json_safe_row(dict(row))
        for row in db.execute(
            select(consent).where(consent.c.source_customer_ref.in_(source_ids))
        ).mappings()
    ]
    if not rows:
        return None
    try:
        doc = consent_to_k10(
            rows,
            customer_id=golden_ref,
            verified_source_to_golden={
                source_id: golden_ref for source_id in source_ids
            },
            cutoff=effective_cutoff,
            global_status=DEMO_GLOBAL_CONSENT_STATUS,
            purpose="MARKETING",
        )
    except ValueError:
        return None
    if doc is None:
        return None
    doc["is_simulated"] = True
    doc["simulated_label"] = SIMULATED_LABEL
    return doc
