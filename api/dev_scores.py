"""Development-only, non-serving score inspection. No prediction-run handoff or persistence."""

import hashlib
import json
import math
from bisect import bisect_right
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, field_validator

from api.models import User
from api.security import require_roles
from services.data.features.snapshot import FIELDS, VERSION
from services.data.models.calibrated_propensity_importance import _parameters
from services.data.models.churn_experiment import FEATURES
from services.data.models.churn_inference import ChurnModel, _finite_numbers
from services.data.models.churn_inference import predict_rows as churn_predict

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
