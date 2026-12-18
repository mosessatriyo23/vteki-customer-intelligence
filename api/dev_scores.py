"""Development-only scoring and pending-review runs; never serving-ready."""

import hashlib
import json
import math
from bisect import bisect_right
from collections import Counter
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from pathlib import Path
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import text
from sqlalchemy.orm import Session
from starlette.requests import Request

from api.audit import get_request_id
from api.database import get_db
from api.model_predictions import _run_response, persist_prediction_import
from api.models import ModelPredictionRun, RFMLifecycleSnapshot, User
from api.security import require_roles
from api.source_revenue import SourceForecastError, _load_batch
from api.synthetic_feed import synthetic_feed_enabled
from services.data.features.snapshot import FIELDS, VERSION
from services.data.models.calibrated_propensity_importance import _parameters
from services.data.models.churn_experiment import FEATURES
from services.data.models.churn_inference import ChurnModel, _finite_numbers
from services.data.models.churn_inference import predict_rows as churn_predict
from services.data.models.churn_reasons import explain
from services.data.models.prediction_contract import PREDICTION_TYPE, build_record
from services.data.models.prediction_contract import (
    PRODUCER_VERSION as CONTRACT_PRODUCER_VERSION,
)
from services.data.models.prediction_review import validate_prediction_import

RUN_PRODUCER_VERSION = "neon-snapshot-scoring-dev-1"
MAX_RUN_CUSTOMERS = 100

router = APIRouter(prefix="/dev/scores", tags=["development-only scores"])
ASSETS = Path(__file__).with_name("dev_score_assets")
# SHA256 of original model_parameters.json / calibration_artifact.json; no holdout or customer data bundled.
SHA256 = {
    "churn": "07026721f181a09f66e71c86b7b9986b6766b7514e0e41b732b1504b49e539d6",
    "retail_purchase30": "75b0944df261d44654bf556202f6fb2c5e4e2b9f8d99c78c4e6cc5d2f024170b",
    "renewal60": "7337b36e6b4b7dda311068d029555e1091272a1aa9de25b85376af7cedf1f905",
}


Feature = Annotated[float, Field(strict=True, ge=0, le=1e12, allow_inf_nan=False)]


class FeatureRow(BaseModel):
    """OpenAPI-visible feature contract, so schema-valid rows are scoreable rows."""

    model_config = ConfigDict(extra="forbid")
    golden_customer_id: str = Field(min_length=1, max_length=128, pattern=r"\S")
    cutoff_at: AwareDatetime
    identity_status: Literal[
        "PROVISIONAL", "REVIEW_REQUIRED", "APPROVED", "REJECTED", "UNKNOWN"
    ]
    feature_version: Literal["event-time-dev-1.0"]
    training_ready: Literal[False]
    identity_time_policy: Literal["CURRENT_SNAPSHOT_RETROSPECTIVE"]
    recency_days: Feature | None
    tenure_days: Feature
    purchase_count_365d: Feature
    retained_revenue_365d: Feature
    purchase_count_60d: Feature
    purchase_count_90d: Feature
    retained_revenue_90d: Feature

    @field_validator("feature_version")
    @classmethod
    def _current_feature_version(cls, value: str) -> str:
        if value != VERSION:
            raise ValueError("Unexpected feature version")
        return value


class ScoreRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    rows: list[FeatureRow] = Field(min_length=1, max_length=100)


@lru_cache(maxsize=1)
def _models() -> dict:
    result = {}
    for name, digest in SHA256.items():
        data = (ASSETS / f"{name}.json").read_bytes()
        if hashlib.sha256(data).hexdigest() != digest:
            raise ValueError("Development score asset checksum mismatch")
        artifact = json.loads(data)
        if (
            artifact.get("development_only") is not True
            or artifact.get("serving_ready") is not False
            or artifact.get("feature_version") != VERSION
            or tuple(artifact.get("features", ())) != FEATURES
        ):
            raise ValueError("Unexpected development score asset contract")
        if name == "churn":
            if (
                artifact.get("model_version") != "moses-fitted-churn-dev-1.0"
                or artifact.get("label_version")
                != "christ-churn90-three-events-dev-1.2"
            ):
                raise ValueError("Unexpected churn artifact identity")
            logistic = artifact["logistic"]
            n = len(FEATURES)
            vectors = {
                key: tuple(
                    _finite_numbers(logistic[key], n, allow_negative=key == "coef")
                )
                for key in ("coef", "scaler_mean", "scaler_scale", "imputer_medians")
            }
            if any(v <= 0 for v in vectors["scaler_scale"]):
                raise ValueError("Invalid scaler")
            result[name] = ChurnModel(
                ASSETS,
                artifact["model_version"],
                VERSION,
                artifact["label_version"],
                _finite_numbers(logistic["intercept"], 1, allow_negative=True)[0],
                **vectors,
                parameters_sha256=digest,
                manifest_sha256="",
                artifact_sha256={},
                train_cutoffs=("2026-03-01T00:00:00+07:00",),
            )
        else:
            _parameters(artifact, name)
            if (
                artifact.get("horizon_days")
                != {"retail_purchase30": 30, "renewal60": 60}[name]
            ):
                raise ValueError("Unexpected horizon")
            result[name] = artifact
    return result


def _validate(rows: list[dict]) -> None:
    seen = set()
    for row in rows:
        if set(row) != set(FIELDS):
            raise ValueError("Rows must exactly match FIELDS")
        customer = row["golden_customer_id"]
        if (
            not isinstance(customer, str)
            or not 0 < len(customer) <= 128
            or not customer.strip()
        ):
            raise ValueError("Invalid customer ID")
        if row["identity_status"] not in (
            "PROVISIONAL",
            "REVIEW_REQUIRED",
            "APPROVED",
            "REJECTED",
            "UNKNOWN",
        ):
            raise ValueError("Invalid identity status")
        if (
            row["feature_version"] != VERSION
            or row["training_ready"] is not False
            or row["identity_time_policy"] != "CURRENT_SNAPSHOT_RETROSPECTIVE"
        ):
            raise ValueError("Invalid feature contract")
        cutoff = row["cutoff_at"]
        if not isinstance(cutoff, str) or len(cutoff) > 40:
            raise ValueError("Invalid cutoff")
        date = datetime.fromisoformat(cutoff)
        if (
            date.tzinfo is None
            or date.utcoffset() is None
            or date > datetime.now(timezone.utc)
        ):
            raise ValueError("Invalid cutoff")
        key = (customer, date)
        if key in seen:
            raise ValueError("Duplicate customer/cutoff")
        seen.add(key)
        for field in FEATURES:
            value = row[field]
            if field == "recency_days" and value is None:
                continue
            if (
                type(value) not in (int, float)
                or not math.isfinite(value)
                or not 0 <= value <= 1e12
            ):
                raise ValueError("Invalid feature value")


def _propensity(artifact: dict, rows: list[dict]) -> list[float]:
    """Pure-Python calibrated score; the offline module needs numpy/scipy, absent from API runtime."""
    model, iso = _parameters(artifact, artifact["target"])
    out = []
    for row in rows:
        z = model["intercept"]
        for i, field in enumerate(FEATURES):
            v = row[field]
            v = model["imputer_medians"][i] if v is None else float(v)
            z += (
                (v - model["scaler_mean"][i])
                / model["scaler_scale"][i]
                * model["coef"][i]
            )
        raw = 1 / (1 + math.exp(-z)) if z >= 0 else math.exp(z) / (1 + math.exp(z))
        x, y = iso["x"], iso["y"]
        if raw <= x[0]:
            out.append(y[0])
        elif raw >= x[-1]:
            out.append(y[-1])
        else:
            j = bisect_right(x, raw) - 1
            out.append(y[j] + (y[j + 1] - y[j]) * (raw - x[j]) / (x[j + 1] - x[j]))
    return out


@router.post(
    "",
    summary="Inspect saved development-only scores; NOT serving ready",
    responses={
        409: {"description": "Feature rows conflict with model contract"},
        503: {"description": "Development score assets unavailable"},
    },
)
def score(
    request: ScoreRequest, _: User = Depends(require_roles("admin", "analyst"))
) -> dict:
    rows = [row.model_dump(mode="json") for row in request.rows]
    churn, retail, renewal = score_features(rows)
    return {
        "development_only": True,
        "serving_ready": False,
        "prediction_run_created": False,
        "scores": [
            {
                "golden_customer_id": row["golden_customer_id"],
                "cutoff_at": row["cutoff_at"],
                "churn_probability": c["churn_probability"],
                "retail_purchase30": r,
                "renewal60": n,
            }
            for row, c, r, n in zip(rows, churn, retail, renewal)
        ],
    }


def score_features(rows: list[dict]) -> tuple[list[dict], list[float], list[float]]:
    """Shared pinned-asset scoring; preserve churn contributions for review records."""
    try:
        _validate(rows)
    except (ValueError, TypeError, OverflowError) as exc:
        raise HTTPException(
            status_code=409, detail="Feature rows conflict with model contract"
        ) from exc
    try:
        models = _models()
    except (ValueError, KeyError, TypeError, OSError, OverflowError) as exc:
        raise HTTPException(
            status_code=503, detail="Development score assets unavailable"
        ) from exc
    now = datetime.now(timezone.utc)
    try:
        churn = churn_predict(models["churn"], rows, generated_at=now)
        retail = _propensity(models["retail_purchase30"], rows)
        renewal = _propensity(models["renewal60"], rows)
    except (ValueError, TypeError, OverflowError) as exc:
        raise HTTPException(
            status_code=409, detail="Feature rows conflict with model contract"
        ) from exc
    return churn, retail, renewal


class ScoreRunRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    source_batch_id: str = Field(pattern=r"^[a-f0-9]{64}$")
    cutoff_at: AwareDatetime


def _snapshot_features(snapshot: RFMLifecycleSnapshot, cutoff: str) -> dict:
    """Feature row from the stored segment, mapped exactly as build_features."""
    if snapshot.rfm_window_days != 365:
        raise ValueError("Snapshot RFM window must be 365 days")
    return {
        "golden_customer_id": snapshot.golden_customer_id,
        "cutoff_at": cutoff,
        "identity_status": snapshot.identity_status,
        "feature_version": VERSION,
        "training_ready": False,
        "identity_time_policy": "CURRENT_SNAPSHOT_RETROSPECTIVE",
        "recency_days": snapshot.recency_days,
        "tenure_days": snapshot.tenure_days,
        "purchase_count_365d": snapshot.frequency,
        "retained_revenue_365d": snapshot.monetary,
        "purchase_count_60d": snapshot.transactions_60d,
        "purchase_count_90d": snapshot.transactions_90d,
        "retained_revenue_90d": snapshot.revenue_90d,
    }


def _review_records(
    snapshots: list[RFMLifecycleSnapshot], cutoff: str
) -> tuple[list[dict], dict, str]:
    rows = [_snapshot_features(snapshot, cutoff) for snapshot in snapshots]
    churn, retail, renewal = score_features(rows)
    # Fingerprint stored inputs and model assets, never generation time.
    input_sha256 = hashlib.sha256(
        json.dumps(
            {
                "rows": rows,
                "snapshots": [
                    {
                        "source_batch_id": s.source_batch_id,
                        "identity_registry_version": s.identity_registry_version,
                        "rule_version": s.rule_version,
                        "lifecycle": s.lifecycle,
                    }
                    for s in snapshots
                ],
                "models": SHA256,
                "contract_producer_version": CONTRACT_PRODUCER_VERSION,
                "producer_version": RUN_PRODUCER_VERSION,
            },
            sort_keys=True,
            allow_nan=False,
        ).encode("utf-8")
    ).hexdigest()
    generated_at = churn[0]["generated_at"]
    records = []
    for snapshot, row, prediction, purchase, renew in zip(
        snapshots, rows, churn, retail, renewal
    ):
        record = build_record(
            prediction, explain(prediction), generated_at=generated_at
        )
        record_reasons = [*record["contract_status_reasons"], "CLV_UNAVAILABLE"]
        records.append(
            {
                **record,
                "contract_status_reasons": record_reasons,
                "churn_score": record["score"],
                "churn_risk_band": record["band"],
                "propensity_purchase": purchase,
                "propensity_renew": renew,
                "propensity_booking": None,
                "propensity_booking_status": "NO_MODEL",
                "lifecycle_stage": snapshot.lifecycle,
                "identity_status": row["identity_status"],
                "source_batch_id": snapshot.source_batch_id,
                "producer_version": RUN_PRODUCER_VERSION,
                "is_simulated": True,
            }
        )
    data = (
        "\n".join(json.dumps(row, sort_keys=True, allow_nan=False) for row in records)
        + "\n"
    ).encode("utf-8")
    manifest = {
        "producer_version": RUN_PRODUCER_VERSION,
        "churn_contract_producer_version": CONTRACT_PRODUCER_VERSION,
        "prediction_type": PREDICTION_TYPE,
        "model_version": records[0]["model_version"],
        "feature_set_version": records[0]["feature_set_version"],
        "label_version": records[0]["label_version"],
        "source_batch_id": snapshots[0].source_batch_id,
        "cutoff_at": cutoff,
        "generated_at": generated_at,
        "input_sha256": input_sha256,
        "model_asset_sha256": SHA256,
        "development_only": True,
        "is_simulated": True,
        "serving_ready": False,
        "approved": False,
        "prediction_id_produced": False,
        "clv_fields_produced": False,
        "clv_blocker": (
            "RFM snapshots hold aggregates only; FRD CLV needs eligible transaction "
            "revenues and an estimated retention table"
        ),
        "propensity_booking": "NOT_PRODUCED_NO_MODEL",
        "rows": len(records),
        "counts_by_contract_status": dict(
            Counter(row["contract_status"] for row in records)
        ),
        "output_sha256": {"records.jsonl": hashlib.sha256(data).hexdigest()},
    }
    return records, manifest, input_sha256


@router.post(
    "/runs",
    status_code=201,
    summary="Create a development-only pending-review run from stored snapshots",
    responses={
        404: {"description": "No snapshots for this batch and cutoff"},
        409: {"description": "Run already exists or snapshots conflict with contract"},
        503: {"description": "Development score assets unavailable"},
    },
)
def create_score_run(
    payload: ScoreRunRequest,
    request: Request,
    db: Session = Depends(get_db),
    actor: User = Depends(require_roles("admin", "analyst")),
) -> dict:
    if not synthetic_feed_enabled():
        raise HTTPException(status_code=403, detail="Synthetic demo feed is disabled")
    # Fail closed via the strict provenance check (status, generator, hash, checksums).
    # Not the forecast allowlist: scoring scope is decided separately.
    try:
        _load_batch(db, payload.source_batch_id)
    except SourceForecastError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc
    try:
        cutoff_utc = payload.cutoff_at.astimezone(timezone.utc)
        cutoff = cutoff_utc.astimezone(timezone(timedelta(hours=7)))
    except (ValueError, OverflowError) as exc:
        raise HTTPException(
            status_code=409, detail="Cutoff outside scoring range"
        ) from exc
    snapshots = (
        db.query(RFMLifecycleSnapshot)
        .filter(
            RFMLifecycleSnapshot.source_batch_id == payload.source_batch_id,
            RFMLifecycleSnapshot.cutoff_at == cutoff_utc,
        )
        .order_by(RFMLifecycleSnapshot.golden_customer_id)
        .limit(MAX_RUN_CUSTOMERS + 1)
        .all()
    )
    if not snapshots:
        raise HTTPException(
            status_code=404, detail="No snapshots for this batch and cutoff"
        )
    if len(snapshots) > MAX_RUN_CUSTOMERS:
        raise HTTPException(
            status_code=409,
            detail=f"At most {MAX_RUN_CUSTOMERS} customers can be scored per run",
        )
    try:
        records, manifest, input_sha256 = _review_records(snapshots, cutoff.isoformat())
    except (ValueError, TypeError, OverflowError) as exc:
        raise HTTPException(
            status_code=409, detail="Snapshots conflict with model contract"
        ) from exc
    # Fresh generated_at changes every manifest hash; idempotency uses inputs.
    if db.get_bind().dialect.name == "postgresql":
        db.execute(
            text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
            {"key": input_sha256},
        )
    existing = (
        db.query(ModelPredictionRun)
        .filter(
            ModelPredictionRun.producer_version == RUN_PRODUCER_VERSION,
            ModelPredictionRun.manifest["input_sha256"].as_string() == input_sha256,
        )
        .first()
    )
    if existing is not None:
        raise HTTPException(
            status_code=409,
            detail=f"These inputs are already scored as run {existing.id}",
        )
    try:
        candidate = validate_prediction_import(
            manifest, records, max_records=MAX_RUN_CUSTOMERS
        )
        run, created = persist_prediction_import(
            db,
            candidate,
            manifest,
            actor_id=actor.id,
            correlation_id=request.state.correlation_id,
            request_id=get_request_id(request),
            audit_details={
                "source_batch_id": payload.source_batch_id,
                "development_only": True,
            },
        )
    except (ValueError, TypeError, OverflowError) as exc:
        raise HTTPException(
            status_code=409, detail="Snapshots conflict with prediction import contract"
        ) from exc
    if not created:
        raise HTTPException(
            status_code=409, detail=f"This manifest is already imported as run {run.id}"
        )
    db.commit()
    db.refresh(run)
    return _run_response(run)
