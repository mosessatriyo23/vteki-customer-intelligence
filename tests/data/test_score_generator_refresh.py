"""Enrichment of churn contract rows into NBA-servable demo rows (no models needed)."""

import hashlib
import json
from datetime import datetime

import pytest

from scripts.score_generator_refresh import (
    PRODUCER_VERSION,
    clv_for_customer,
    enrich_record,
    finalize,
    to_ai_scores,
)
from services.data.models.prediction_review import validate_prediction_import
from services.data.models.score_contract import validate_score_handoff
from services.decision.nba.serving import lookup_scores

GOLDEN = "3afd3f3f-0433-5f00-a40a-f57a0f50521d"
CUTOFF = "2026-12-05T23:59:59+07:00"
KNOWN_AT = datetime.fromisoformat("2026-12-09T12:00:00+07:00")
FACTORS = {"ACTIVE": 0.9, "LOYAL": 1.0}


def churn_record(**overrides):
    record = {
        "customer_id": GOLDEN,
        "cutoff_at": CUTOFF,
        "prediction_type": "CHURN",
        "score": 0.42,
        "band": "MEDIUM",
        "reason_codes": [
            {"code": c, "direction": "INCREASES_RISK", "log_odds_contribution": 0.2}
            for c in ("PURCHASE_RECENCY", "TENURE", "RETAINED_REVENUE_365D")
        ],
        "model_version": "moses-fitted-churn-dev-1.0",
        "feature_set_version": "event-time-dev-1.0",
        "label_version": "christ-churn90-three-events-dev-1.2",
        "contract_status": "SCHEMA_PARTIAL",
        "development_only": True,
        "serving_ready": False,
        "approved": False,
    }
    return record | overrides


def clv(revenues, segment="ACTIVE"):
    return clv_for_customer(
        GOLDEN,
        revenues,
        segment,
        factors=FACTORS,
        retention_version="ret-v1",
        computed_at=KNOWN_AT,
    )


def test_clv_forward_uses_segment_factor_and_keeps_frd_tier_separately():
    result = clv([300_000, 300_000])
    assert result["clv_amount"] == pytest.approx(600_000 + 600_000 * 0.9)
    assert result["clv_tier"] == "PLATINUM"
    assert result["clv_tier_frd"] == "PLATINUM"
    assert result["clv_retention_factor"] == 0.9


def test_frd_bronze_maps_to_validator_insufficient_history():
    result = clv([50_000, 40_000], segment="LOYAL")
    assert result["clv_tier_frd"] == "BRONZE"
    assert result["clv_tier"] == "INSUFFICIENT_HISTORY"
    assert result["clv_amount"] == pytest.approx(180_000)


def test_single_transaction_is_insufficient_history_with_observed_value_only():
    result = clv([700_000])
    assert result["clv_tier"] == "INSUFFICIENT_HISTORY"
    assert result["clv_forward_value"] is None
    assert result["clv_amount"] == 700_000


def test_segment_without_estimated_factor_gets_no_clv_instead_of_a_default():
    result = clv([300_000, 300_000], segment="DORMANT")
    assert result["clv_amount"] is None
    assert result["clv_tier"] is None
    assert result["clv_status"] == "FORWARD_UNAVAILABLE"


def enriched(**clv_overrides):
    return enrich_record(
        churn_record(),
        propensity_purchase=0.31,
        propensity_renew=0.77,
        clv=clv([300_000, 300_000]) | clv_overrides,
        lifecycle_stage="ACTIVE",
    )


def test_enriched_row_passes_frozen_score_contract_and_serving_lookup():
    row = enriched()
    assert row["is_simulated"] is True
    assert row["churn_risk_band"] == row["band"] == "MEDIUM"
    assert row["serving_ready"] is False and row["approved"] is False
    result = validate_score_handoff(
        to_ai_scores(row), expected_customer_id=GOLDEN, known_at=KNOWN_AT
    )
    assert result.valid, result.errors
    served = lookup_scores(
        {
            "customer_id": GOLDEN,
            "churn_score": row["score"],
            "churn_risk_band": row["band"],
            "propensity_purchase": row["propensity_purchase"],
            "propensity_renew": row["propensity_renew"],
            "clv_amount": row["clv_amount"],
            "clv_tier": row["clv_tier"],
            "lifecycle_stage": row["lifecycle_stage"],
            "score_generated_at": row["cutoff_at"],
            "reason_codes": [r["code"] for r in row["reason_codes"]],
            "contract_status": "CONTRACT_COMPLIANT",
            "model_version": row["model_version"],
            "review_status": "reviewed",
            "reviewed_by": 2,
            "submitted_by": 1,
            "usage_approved": True,
        },
        customer_id=GOLDEN,
    )
    assert served.usable, served.unavailable_reason


def test_missing_propensity_is_not_filled():
    with pytest.raises(ValueError):
        enrich_record(
            churn_record(),
            propensity_purchase=None,
            propensity_renew=0.5,
            clv=clv([300_000, 300_000]),
            lifecycle_stage="ACTIVE",
        )


def test_finalized_artifact_is_accepted_by_the_import_validator():
    rows = [enriched()]
    churn_manifest = {
        "model_version": rows[0]["model_version"],
        "feature_set_version": rows[0]["feature_set_version"],
        "label_version": rows[0]["label_version"],
        "prediction_type": "CHURN",
        "rows": 999,
        "producer_version": "prediction-contract-dev-v4",
        "serving_ready": True,
    }
    manifest, data = finalize(rows, churn_manifest, extra={"note": "x"})
    assert manifest["producer_version"] == PRODUCER_VERSION
    assert manifest["is_simulated"] is True
    assert manifest["serving_ready"] is False and manifest["approved"] is False
    assert manifest["rows"] == 1
    assert manifest["note"] == "x"
    assert manifest["counts_by_clv_tier"] == {"PLATINUM": 1}
    assert (
        manifest["output_sha256"]["records.jsonl"] == hashlib.sha256(data).hexdigest()
    )
    records = [json.loads(line) for line in data.decode().splitlines()]
    candidate = validate_prediction_import(manifest, records)
    assert candidate.records[0]["clv_tier"] == "PLATINUM"
