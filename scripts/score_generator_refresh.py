"""Score a generator demo package into one NBA-servable CHURN prediction import.

Offline, development-only. Every number comes from existing producers run on the
package; nothing is hand-made or defaulted:

* churn: Moses' fitted logistic model (``churn_inference`` -> ``churn_reasons`` ->
  ``prediction_contract``), no retraining;
* propensity: saved isotonic calibrations (``calibrated_propensity_inference``),
  retail_purchase30 -> ``propensity_purchase``, renewal60 -> ``propensity_renew``
  (booking has no model and is not produced);
* CLV: ``frd_clv`` with 12 months of observed actual revenue and an empirical
  lifecycle retention table (``clv_retention``); segments without an estimated
  factor get no CLV rather than a default;
* lifecycle_stage: the frozen ``lifecycle()`` output in the package segments.csv.

Rows stay ``SCHEMA_PARTIAL`` (uncalibrated churn, unapproved taxonomy, no
prediction_id). Serving in the demo relies on CR-DEMO-01, which needs
``is_simulated`` on the run and rows, ``usage_approved`` by a different person and
``VTEKI_ALLOW_SYNTHETIC_DEMO=true``. Ground-truth files are never read.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
from collections import Counter
from datetime import datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from typing import cast

from services.data.models.frd_clv import CLVMethod, calculate_frd_clv
from services.data.models.score_contract import validate_score_handoff
from services.decision.nba.engine import AIScores
from services.decision.nba.serving import lookup_scores

PRODUCER_VERSION = "generator-refresh-scoring-dev-1"
CLV_METHOD_VERSION = "frd-clv-lifecycle-retention-dev-1"
#: Numerical guard only; no business cap is approved. Reported if ever hit.
CLV_VALUE_CAP = 1_000_000_000_000
VALIDATOR_TIERS = ("PLATINUM", "GOLD", "SILVER", "INSUFFICIENT_HISTORY")
PROPENSITY_TARGETS = {
    "propensity_purchase": "retail_purchase30",
    "propensity_renew": "renewal60",
}


def _rupiah(value: float) -> int:
    return int(Decimal(str(value)).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def clv_for_customer(
    customer_id: str,
    revenues: list[int],
    segment: str,
    *,
    factors: dict[str, float],
    retention_version: str,
    computed_at: datetime,
) -> dict:
    """FRD CLV keyed by lifecycle segment; FRD tier kept beside a validator tier."""
    result = calculate_frd_clv(
        customer_id=customer_id,
        actual_revenues=list(revenues),
        observation_months=12,
        # frd_clv names the key "churn band"; the approved v1.5 semantics key
        # the factor by lifecycle segment, so the segment is passed here.
        churn_band=segment,
        churn_model_version=retention_version,
        method=CLVMethod(CLV_METHOD_VERSION, CLV_VALUE_CAP, factors, True),
        computed_at=computed_at,
    )
    frd_tier = result["value_tier"]
    if result["status"] == "FORWARD_UNAVAILABLE":
        amount, tier = None, None
    elif frd_tier == "INSUFFICIENT_HISTORY":
        amount, tier = result["historical_value"], "INSUFFICIENT_HISTORY"
    else:
        amount = cast(float, result["historical_value"]) + cast(
            float, result["forward_value"]
        )
        # target_definitions v1.5: total < Rp200k groups under INSUFFICIENT_HISTORY.
        tier = frd_tier if frd_tier in VALIDATOR_TIERS else "INSUFFICIENT_HISTORY"
    return {
        "clv_amount": None if amount is None else _rupiah(cast(float, amount)),
        "clv_tier": tier,
        "clv_tier_frd": frd_tier,
        "clv_historical_value": result["historical_value"],
        "clv_forward_value": result["forward_value"],
        "clv_retention_factor": (
            factors.get(segment) if result["forward_value"] is not None else None
        ),
        "clv_retention_version": retention_version,
        "clv_status": result["status"],
        "clv_reason": result["reason"],
        "clv_capped": result["capped_flag"],
        "clv_method_version": CLV_METHOD_VERSION,
        "clv_transaction_count_12m": len(revenues),
        "clv_revenue_not_profit": True,
        "clv_method_approved": False,
    }


def _probability(name: str, value: object) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{name} is missing")
    if not 0 <= value <= 1:
        raise ValueError(f"{name} must be within [0, 1]")
    return float(value)


def enrich_record(
    record: dict,
    *,
    propensity_purchase: object,
    propensity_renew: object,
    clv: dict,
    lifecycle_stage: str,
) -> dict:
    """Add the NBA source_record fields to one churn contract row."""
    if not lifecycle_stage:
        raise ValueError("lifecycle_stage is missing")
    row = {
        **record,
        **clv,
        "churn_score": record["score"],
        "churn_risk_band": record["band"],
        "propensity_purchase": _probability("propensity_purchase", propensity_purchase),
        "propensity_renew": _probability("propensity_renew", propensity_renew),
        "propensity_booking": None,
        "propensity_booking_status": "NO_MODEL",
        "lifecycle_stage": lifecycle_stage,
        "is_simulated": True,
        "data_source": "generator/generate.py synthetic output",
        "producer_version": PRODUCER_VERSION,
        "serving_ready": False,
        "approved": False,
    }
    if clv["clv_amount"] is None:
        row["contract_status_reasons"] = [
            *record.get("contract_status_reasons", []),
            "CLV_UNAVAILABLE",
        ]
    return row


def to_ai_scores(row: dict) -> AIScores:
    """Mirror api.decision_inputs: score age comes from cutoff_at."""
    return AIScores(
        customer_id=row["customer_id"],
        churn_score=row["score"],
        churn_risk_band=row["band"],
        propensity_purchase=row["propensity_purchase"],
        propensity_renew=row["propensity_renew"],
        clv_amount=row["clv_amount"],
        clv_tier=row["clv_tier"],
        lifecycle_stage=row["lifecycle_stage"],
        score_generated_at=datetime.fromisoformat(row["cutoff_at"]),
        reason_codes=[r["code"] for r in row["reason_codes"]],
    )


def finalize(rows: list[dict], churn_manifest: dict, *, extra: dict):
    lines = [json.dumps(r, sort_keys=True, allow_nan=False) for r in rows]
    data = ("\n".join(lines) + "\n").encode("utf-8")
    manifest = {
        **churn_manifest,
        **extra,
        "producer_version": PRODUCER_VERSION,
        "churn_contract_producer_version": churn_manifest.get("producer_version"),
        "development_only": True,
        "serving_ready": False,
        "approved": False,
        "prediction_id_produced": False,
        "clv_fields_produced": True,
        "is_simulated": True,
        "rows": len(rows),
        "counts_by_contract_status": dict(Counter(r["contract_status"] for r in rows)),
        "counts_by_band": dict(Counter(r["band"] for r in rows)),
        "counts_by_clv_tier": dict(Counter(str(r["clv_tier"]) for r in rows)),
        "counts_by_clv_tier_frd": dict(Counter(str(r["clv_tier_frd"]) for r in rows)),
        "counts_by_lifecycle": dict(Counter(r["lifecycle_stage"] for r in rows)),
        "output_sha256": {"records.jsonl": hashlib.sha256(data).hexdigest()},
    }
    return manifest, data


def _read_csv(path: Path) -> list[dict]:
    with Path(path).open(newline="", encoding="utf-8") as stream:
        return list(csv.DictReader(stream))


def run(args: argparse.Namespace) -> dict:
    from services.data.features.cli import run as build_features
    from services.data.models import (
        calibrated_propensity_inference,
        churn_inference,
        churn_reasons,
        prediction_contract,
    )
    from services.data.models.clv_retention import qualifying_transactions

    out = Path(args.output_dir).resolve()
    for path in (args.package, args.resolution, args.segments, args.retention_table):
        if any(part.lower() == "ground_truth" for part in Path(path).parts):
            raise ValueError("ground_truth paths are not allowed")
    if out.exists():
        raise ValueError("Use a new output directory")
    work = out / "work"
    cutoff = datetime.fromisoformat(args.cutoff_at)
    generated_at = datetime.fromisoformat(args.generated_at)
    build_features(args.package, args.resolution, work / "features", [cutoff])
    churn_inference.run(
        args.churn_model_dir, work / "features", work / "churn", generated_at
    )
    churn_reasons.run(work / "churn", work / "reasons")
    churn_manifest = prediction_contract.run(
        work / "churn", work / "reasons", work / "contract"
    )
    propensity: dict[str, dict[str, float]] = {}
    propensity_versions = {}
    for field, target in PROPENSITY_TARGETS.items():
        model_dir = (
            args.retail_model_dir
            if field == "propensity_purchase"
            else (args.renewal_model_dir)
        )
        result = calibrated_propensity_inference.run(
            model_dir,
            work / "features",
            target,
            work / target,
            generated_at=generated_at,
        )
        predictions = json.loads(
            (work / target / "calibrated_predictions.json").read_text("utf-8")
        )
        propensity[field] = {
            p["golden_customer_id"]: p["calibrated_probability"] for p in predictions
        }
        propensity_versions[field] = {
            "target": target,
            "model_version": result["model_version"],
            "calibration_status": result["calibration_status"],
            "model_artifact_sha256": result["model_artifact_sha256"],
        }
    retention = json.loads(Path(args.retention_table).read_text("utf-8"))
    factors = {
        segment: cell["retention_factor"]
        for segment, cell in retention["segments"].items()
        if cell["status"] == "ESTIMATED"
    }
    lifecycle = {
        r["golden_customer_id"]: r["lifecycle"] for r in _read_csv(args.segments)
    }
    if {r["cutoff_at"] for r in _read_csv(args.segments)} != {cutoff.isoformat()}:
        raise ValueError("segments.csv cutoff differs from the scoring cutoff")
    revenues: dict[str, list[int]] = {}
    window_start = cutoff - timedelta(days=365)
    for golden, moment, amount in qualifying_transactions(
        args.package, args.resolution
    ):
        if window_start < moment <= cutoff:
            revenues.setdefault(golden, []).append(amount)
    rows = []
    for line in (work / "contract" / "records.jsonl").read_text("utf-8").splitlines():
        record = json.loads(line)
        golden = record["customer_id"]
        rows.append(
            enrich_record(
                record,
                propensity_purchase=propensity["propensity_purchase"].get(golden),
                propensity_renew=propensity["propensity_renew"].get(golden),
                clv=clv_for_customer(
                    golden,
                    revenues.get(golden, []),
                    lifecycle[golden],
                    factors=factors,
                    retention_version=retention["version"],
                    computed_at=generated_at,
                ),
                lifecycle_stage=lifecycle[golden],
            )
        )
    known_at = datetime.fromisoformat(args.known_at)
    handoff_errors: Counter = Counter()
    passed = served = 0
    for row in rows:
        check = validate_score_handoff(
            to_ai_scores(row),
            expected_customer_id=row["customer_id"],
            known_at=known_at,
        )
        passed += check.valid
        handoff_errors.update(check.errors)
        # Simulate an approved, independently reviewed run with CR-DEMO-01 applied.
        lookup = lookup_scores(
            {
                "customer_id": row["customer_id"],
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
                "review_status": "reviewed",
                "reviewed_by": "reviewer",
                "submitted_by": "submitter",
                "usage_approved": True,
            },
            customer_id=row["customer_id"],
        )
        served += lookup.usable
    package_manifest = json.loads(
        (Path(args.package) / "generation_manifest.json").read_text("utf-8")
    )
    manifest, data = finalize(
        rows,
        churn_manifest,
        extra={
            "source_package": {
                "generator": package_manifest.get("generator"),
                "as_of_date": package_manifest["as_of_date"],
                "seed": package_manifest.get("seed"),
                "batch_id": args.batch_id,
            },
            "propensity_models": propensity_versions,
            "propensity_booking": "NOT_PRODUCED_NO_MODEL",
            "clv_method_version": CLV_METHOD_VERSION,
            "clv_retention_table": {
                k: retention[k]
                for k in ("version", "cutoff_at", "outcome_end_at", "segments")
            },
            "clv_tier_mapping": (
                "clv_tier is validator-accepted; FRD BRONZE (<Rp200k, >=2 txn) "
                "maps to INSUFFICIENT_HISTORY; FRD tier kept in clv_tier_frd"
            ),
            "attribution_status": "AWAITING_OUTCOMES",
            "score_generated_at_policy": "NBA uses cutoff_at (api/decision_inputs.py)",
            "handoff_validation": {
                "known_at": known_at.isoformat(),
                "passed": passed,
                "failed": len(rows) - passed,
                "errors": dict(handoff_errors),
                "serving_lookup_usable_if_approved": served,
            },
        },
    )
    out.mkdir(parents=True, exist_ok=True)
    # contract_manifest.json is the name the prediction_import worker reads;
    # import_request.json is the body for POST /model-predictions/runs/import.
    (out / "records.jsonl").write_bytes(data)
    (out / "contract_manifest.json").write_text(
        json.dumps(manifest, indent=2, sort_keys=True, allow_nan=False) + "\n",
        encoding="utf-8",
    )
    (out / "import_request.json").write_text(
        json.dumps(
            {
                "manifest": manifest,
                "records": [json.loads(x) for x in data.splitlines()],
            },
            allow_nan=False,
        ),
        encoding="utf-8",
    )
    return manifest


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    for name in (
        "package",
        "resolution",
        "segments",
        "retention-table",
        "churn-model-dir",
        "retail-model-dir",
        "renewal-model-dir",
        "output-dir",
    ):
        parser.add_argument(f"--{name}", type=Path, required=True)
    parser.add_argument("--cutoff-at", required=True)
    parser.add_argument("--generated-at", required=True)
    parser.add_argument("--known-at", required=True)
    parser.add_argument("--batch-id", required=True)
    args = parser.parse_args()
    result = run(args)
    print(
        json.dumps(
            {
                k: result[k]
                for k in (
                    "rows",
                    "counts_by_band",
                    "counts_by_clv_tier",
                    "counts_by_lifecycle",
                    "handoff_validation",
                )
            }
        )
    )


if __name__ == "__main__":
    main()
