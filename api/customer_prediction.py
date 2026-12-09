"""Latest approved CHURN prediction for one Golden customer (FR-C360-001).

Read-only. Only rows from a CHURN run that is independently reviewed AND approved
for use are shown. Everything else is NOT_SCORED with an explicit reason; values
are never filled in or derived here.
"""

from datetime import datetime, timedelta, timezone
from typing import Any, Literal

from sqlalchemy.orm import Session

from api.decision_inputs import CHURN_PREDICTION_TYPE, _aware_instant
from api.models import ModelPredictionRecord, ModelPredictionRun
from services.decision.nba.engine import DEFAULT_SCORE_VALIDITY_DAYS

MODEL_READ_ROLES = frozenset({"admin", "analyst"})

NO_APPROVED_RUN = "NO_APPROVED_RUN"
NOT_IN_RUN = "NOT_IN_RUN"
EXPIRED = "EXPIRED"
INSUFFICIENT_ROLE = "INSUFFICIENT_ROLE"

PredictionStatus = Literal["SCORED", "NOT_SCORED", "RESTRICTED"]


def _approved(run: ModelPredictionRun) -> bool:
    return (
        run.prediction_type == CHURN_PREDICTION_TYPE
        and run.review_status == "reviewed"
        and run.usage_approved is True
        and run.reviewed_by is not None
        and run.reviewed_by != run.submitted_by
    )


def _number(value: object) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value)


def _text(value: object) -> str | None:
    return value if isinstance(value, str) and value.strip() else None


def restricted(golden_id: str) -> dict[str, Any]:
    return {
        "golden_customer_id": golden_id,
        "status": "RESTRICTED",
        "reason": INSUFFICIENT_ROLE,
    }


def latest_prediction(
    db: Session, golden_id: str, now: datetime | None = None
) -> dict[str, Any]:
    moment = now or datetime.now(timezone.utc)
    approved_run_exists = any(
        _approved(run)
        for run in db.query(ModelPredictionRun)
        .filter(ModelPredictionRun.prediction_type == CHURN_PREDICTION_TYPE)
        .all()
    )
    if not approved_run_exists:
        return {
            "golden_customer_id": golden_id,
            "status": "NOT_SCORED",
            "reason": NO_APPROVED_RUN,
        }

    keyed = []
    for record, run in (
        db.query(ModelPredictionRecord, ModelPredictionRun)
        .join(ModelPredictionRun, ModelPredictionRun.id == ModelPredictionRecord.run_id)
        .filter(ModelPredictionRecord.customer_id == golden_id)
        .all()
    ):
        cutoff = _aware_instant(record.cutoff_at)
        # A row without an orderable, offset-aware cutoff cannot be dated or expired.
        if not _approved(run) or cutoff is None:
            continue
        imported = run.imported_at
        if imported.tzinfo is None:
            imported = imported.replace(tzinfo=timezone.utc)
        keyed.append(((cutoff, imported, record.id), record, run, cutoff))
    if not keyed:
        return {
            "golden_customer_id": golden_id,
            "status": "NOT_SCORED",
            "reason": NOT_IN_RUN,
        }

    _, record, run, cutoff = max(keyed, key=lambda item: item[0])
    valid_until = cutoff + timedelta(days=DEFAULT_SCORE_VALIDITY_DAYS)
    meta = {
        "golden_customer_id": golden_id,
        "run_id": run.id,
        "model_version": run.model_version,
        "cutoff_at": record.cutoff_at,
        "valid_until": valid_until.isoformat(),
        "validity_days": DEFAULT_SCORE_VALIDITY_DAYS,
    }
    if moment > valid_until:
        return {**meta, "status": "NOT_SCORED", "reason": EXPIRED}

    source = record.source_record if isinstance(record.source_record, dict) else {}
    raw_reasons = record.reason_codes if isinstance(record.reason_codes, list) else []
    reason_codes = [
        str(item.get("code")) if isinstance(item, dict) else str(item)
        for item in raw_reasons
        if (item.get("code") if isinstance(item, dict) else item)
    ]
    display = source.get("reason_display")
    reason_texts = []
    if isinstance(display, dict) and isinstance(display.get("reasons"), list):
        reason_texts = [
            item["text"]
            for item in display["reasons"]
            if isinstance(item, dict) and _text(item.get("text"))
        ]
    clv_fields = {
        key: value
        for key, value in sorted(source.items())
        if key.startswith("clv_")
        and (value is None or isinstance(value, (str, int, float)))
        and not isinstance(value, bool)
    }
    return {
        **meta,
        "status": "SCORED",
        "reason": None,
        "churn_score": record.score,
        "churn_band": record.band,
        "reason_codes": reason_codes,
        "reason_texts": reason_texts,
        "contract_status": record.contract_status,
        "calibration_version": _text(source.get("calibration_version")),
        "score_is_calibrated": source.get("score_is_calibrated") is True,
        "propensity_purchase": _number(source.get("propensity_purchase")),
        "propensity_renew": _number(source.get("propensity_renew")),
        "lifecycle_stage": _text(source.get("lifecycle_stage")),
        "clv_amount": _number(source.get("clv_amount")),
        "clv_tier": _text(source.get("clv_tier")),
        "clv_tier_frd": _text(source.get("clv_tier_frd")),
        "clv_fields": clv_fields,
        "is_simulated": source.get("is_simulated") is True,
    }
