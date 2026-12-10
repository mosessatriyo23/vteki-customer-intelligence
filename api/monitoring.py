import math
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session
from starlette.requests import Request

from api.audit import record_audit_event
from api.database import get_db
from api.decision_metrics import monitoring_metrics_for_api
from api.models import (
    AuditEvent,
    Campaign,
    CampaignMeasurement,
    ModelDriftMetric,
    PipelineRun,
    User,
)
from api.security import require_roles

router = APIRouter(prefix="/monitoring", tags=["management monitoring"])


class DriftMetricCreate(BaseModel):
    # ml.model_drift_metrics.model_name is VARCHAR(64) in migration 0005;
    # reject longer names with 422 instead of failing the insert with 500.
    model_name: str = Field(min_length=1, max_length=64, pattern=r"^[^\x00]*$")
    metric_name: str = Field(min_length=1, max_length=100, pattern=r"^[^\x00]*$")
    metric_value: float = Field(strict=True, allow_inf_nan=False)
    threshold: float = Field(ge=0, strict=True, allow_inf_nan=False)


class MeasurementCreate(BaseModel):
    model_config = ConfigDict(
        json_schema_extra={
            "oneOf": [
                {
                    "properties": {
                        "measurement_status": {"const": "COMPUTED"},
                        "observed_value": {"type": "number"},
                        "incremental_value": {"type": "number"},
                    },
                    "required": ["observed_value", "incremental_value"],
                },
                {
                    "properties": {
                        "measurement_status": {"const": "COMPUTED"},
                        "observed_value": {"type": "null"},
                        "incremental_value": {"type": "null"},
                    }
                },
                {
                    "properties": {
                        "measurement_status": {"const": "AWAITING_OUTCOMES"},
                        "observed_value": {"type": "null"},
                        "incremental_value": {"type": "null"},
                    },
                },
                {
                    "properties": {
                        "measurement_status": {"const": "CONTROL_GROUP_EMPTY"},
                        "observed_value": {"type": "null"},
                        "incremental_value": {"type": "null"},
                    },
                },
            ]
        }
    )

    campaign_id: int = Field(ge=1, le=2_147_483_647, strict=True)
    metric_name: str = Field(min_length=1, max_length=100, pattern=r"^[^\x00]*$")
    observed_value: float | None = Field(default=None, strict=True, allow_inf_nan=False)
    incremental_value: float | None = Field(
        default=None, strict=True, allow_inf_nan=False
    )
    source_mode: Literal["simulated", "unclassified"] = "unclassified"
    measurement_status: Literal[
        "COMPUTED", "AWAITING_OUTCOMES", "CONTROL_GROUP_EMPTY"
    ] = "COMPUTED"

    @field_validator("campaign_id", mode="before")
    @classmethod
    def normalize_integral_campaign_id(cls, value: object) -> object:
        # OpenAPI integer also permits JSON numbers such as 262144.0.
        # Keep strict validation for booleans, strings and fractions.
        if isinstance(value, float) and value.is_integer():
            return int(value)
        return value

    @field_validator("observed_value", "incremental_value", mode="after")
    @classmethod
    def require_finite_optional_measurements(cls, value: float | None) -> float | None:
        if value is not None and not math.isfinite(value):
            raise ValueError("measurement values must be finite")
        return value

    @field_validator("measurement_status", mode="after")
    @classmethod
    def check_measurement_status(cls, value: str, info):
        observed = info.data.get("observed_value")
        incremental = info.data.get("incremental_value")
        if value in {"AWAITING_OUTCOMES", "CONTROL_GROUP_EMPTY"}:
            if observed is not None or incremental is not None:
                raise ValueError("awaiting outcomes cannot include measurement values")
        elif observed is None and incremental is None:
            # The OpenAPI schema permits null measurements. Preserve that valid
            # request, but record it honestly as pending instead of COMPUTED.
            return "AWAITING_OUTCOMES"
        elif observed is None or incremental is None:
            raise ValueError("computed measurement values are required")
        return value


@router.get("/dashboard")
def dashboard(
    limit: int = Query(default=20, ge=1, le=100),
    db: Session = Depends(get_db),
    actor: User = Depends(
        require_roles("admin", "analyst", "operator", "campaign_manager")
    ),
) -> dict:
    section_status: dict[str, str] = {}

    def _safe_query(key: str, fn):
        try:
            with db.begin_nested():
                rows = fn()
            section_status[key] = "available"
            return rows
        except SQLAlchemyError:
            section_status[key] = "unavailable"
            return []

    drift = _safe_query(
        "drift",
        lambda: db.query(ModelDriftMetric)
        .order_by(ModelDriftMetric.measured_at.desc())
        .limit(limit)
        .all(),
    )
    measurements = _safe_query(
        "campaign_measurements",
        lambda: db.query(CampaignMeasurement)
        .order_by(CampaignMeasurement.measured_at.desc())
        .limit(limit)
        .all(),
    )
    actor_roles = {role.name for role in actor.roles}
    can_read_audit = bool(actor_roles.intersection({"admin", "analyst"}))
    if can_read_audit:
        audit = _safe_query(
            "audit",
            lambda: db.query(AuditEvent)
            .order_by(AuditEvent.occurred_at.desc())
            .limit(limit)
            .all(),
        )
    else:
        section_status["audit"] = "restricted"
        audit = []
    pipeline_runs = _safe_query(
        "pipeline_runs",
        lambda: db.query(PipelineRun)
        .order_by(PipelineRun.started_at.desc())
        .limit(limit)
        .all(),
    )

    if any(v == "unavailable" for v in section_status.values()):
        health_status = "unavailable"
    elif any(item.status == "drift" for item in drift) or any(
        item.status == "failed" for item in pipeline_runs
    ):
        health_status = "warning"
    elif not drift and not pipeline_runs and not measurements:
        health_status = "not_configured"
    else:
        health_status = "healthy"

    return {
        "health_status": health_status,
        "section_status": section_status,
        "drift": [
            {
                "model": item.model_name,
                "metric": item.metric_name,
                "value": item.metric_value,
                "threshold": item.threshold,
                "status": item.status,
                "measured_at": item.measured_at,
            }
            for item in drift
        ],
        "campaign_measurements": [
            {
                "campaign_id": item.campaign_id,
                "metric": item.metric_name,
                "observed": item.observed_value,
                "incremental": item.incremental_value,
                "source_mode": item.source_mode,
                "measurement_status": item.measurement_status,
                "measured_at": item.measured_at,
            }
            for item in measurements
        ],
        "audit": [
            {
                "request_id": item.request_id,
                "correlation_id": item.correlation_id,
                "event_type": item.event_type,
                "actor_id": item.actor_id,
                "entity_type": item.entity_type,
                "entity_id": item.entity_id,
                "method": item.method,
                "path": item.path,
                "status_code": item.status_code,
                "occurred_at": item.occurred_at,
            }
            for item in audit
        ],
        "pipeline_runs": [
            {
                "id": item.id,
                "status": item.status,
                "started_at": item.started_at,
                "finished_at": item.finished_at,
                "step_results": item.step_results,
                "error_summary": (
                    item.error_summary if "operator" in actor_roles else None
                ),
            }
            for item in pipeline_runs
        ],
    }


@router.get("/metrics")
def monitoring_metrics(
    db: Session = Depends(get_db),
    _: User = Depends(
        require_roles("admin", "analyst", "operator", "campaign_manager")
    ),
) -> dict:
    """Metrik agregat Modul B: aksi teratas, NO_ACTION vs aktif, supresi, proyeksi EV."""
    return monitoring_metrics_for_api(db)


@router.post("/drift", status_code=201)
def record_drift(
    payload: DriftMetricCreate,
    request: Request,
    db: Session = Depends(get_db),
    actor: User = Depends(require_roles("admin", "operator")),
) -> dict[str, int | str]:
    status = "drift" if payload.metric_value > payload.threshold else "healthy"
    metric = ModelDriftMetric(
        model_name=payload.model_name,
        metric_name=payload.metric_name,
        metric_value=payload.metric_value,
        threshold=payload.threshold,
        status=status,
    )
    db.add(metric)
    db.flush()
    record_audit_event(
        db,
        request_id=request.state.request_id,
        correlation_id=request.state.correlation_id,
        event_type="model.drift_measured",
        actor_id=actor.id,
        entity_type="model",
        entity_id=payload.model_name,
        details={
            "metric": payload.metric_name,
            "value": payload.metric_value,
            "threshold": payload.threshold,
            "status": status,
        },
    )
    db.commit()
    return {"id": metric.id, "status": status}


@router.post("/measurements", status_code=201)
def record_measurement(
    payload: MeasurementCreate,
    request: Request,
    db: Session = Depends(get_db),
    actor: User = Depends(require_roles("admin", "analyst")),
) -> dict[str, int | str]:
    if db.get(Campaign, payload.campaign_id) is None:
        raise HTTPException(status_code=404, detail="Campaign not found")
    measurement = CampaignMeasurement(**payload.model_dump())
    db.add(measurement)
    db.flush()
    record_audit_event(
        db,
        request_id=request.state.request_id,
        correlation_id=request.state.correlation_id,
        event_type="campaign.measured",
        actor_id=actor.id,
        entity_type="campaign",
        entity_id=measurement.campaign_id,
        details={
            "metric": measurement.metric_name,
            "observed": measurement.observed_value,
            "incremental": measurement.incremental_value,
            "source_mode": measurement.source_mode,
            "measurement_status": measurement.measurement_status,
        },
    )
    db.commit()
    return {"id": measurement.id, "status": "recorded"}
