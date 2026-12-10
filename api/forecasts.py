"""Revenue forecasting endpoints (Iterasi 2 + Item #8). Proyeksi hanya asumsi sampai outcome ada."""

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from api.audit import record_audit_event
from api.database import get_db
from api.models import CampaignMeasurement, ForecastRun, User
from api.security import require_roles
from api.source_revenue import SourceForecastError, build_source_revenue_forecast
from api.source_segments import build_scenario

router = APIRouter(prefix="/forecasts", tags=["revenue forecasting"])
READ_ROLES = ("admin", "analyst", "campaign_manager", "operator")
# FRD 4.2: forecasting is readable by analysts/finance, campaign and management
# personas; LP/RM (operator) has no forecast access.
SOURCE_FORECAST_ROLES = ("admin", "analyst", "campaign_manager")


class ScenarioIn(BaseModel):
    """Both inputs are required together; expressed in the schema, not a validator."""

    planned_audience_size: int = Field(ge=0, le=10_000_000)
    assumed_incremental_revenue_per_customer: float = Field(
        ge=0, le=10_000_000, allow_inf_nan=False
    )


class ForecastRunIn(BaseModel):
    source_batch_id: str = Field(pattern=r"^[a-f0-9]{64}$")
    horizon_months: int = Field(default=3, ge=1, le=3)
    scenario: ScenarioIn | None = None


def build_forecast_response(*, computed_measurements: int) -> dict:
    base = {
        "label": "ASSUMPTION_ONLY",
        "horizons_months": [1, 2, 3],
        "currency": "IDR",
        "scenarios": None,
    }
    if computed_measurements == 0:
        return {
            **base,
            "status": "AWAITING_OUTCOMES",
            "reason": "Belum ada hasil pengukuran kampanye yang terhitung.",
        }
    return {
        **base,
        "status": "PROJECTION_NOT_WIRED",
        "reason": "Hasil pengukuran ada, tetapi proyeksi belum dihubungkan ke endpoint ini.",
    }


@router.get("/revenue")
def get_source_revenue_forecast(
    source_batch_id: str = Query(..., pattern=r"^[a-f0-9]{64}$"),
    horizon_months: int = Query(3, ge=1, le=3),
    db: Session = Depends(get_db),
    _: User = Depends(require_roles(*SOURCE_FORECAST_ROLES)),
) -> dict:
    try:
        return build_source_revenue_forecast(db, source_batch_id, horizon_months)
    except SourceForecastError as error:
        raise HTTPException(error.status_code, error.detail) from None


@router.post("/revenue/runs", status_code=201)
def create_source_forecast_run(
    payload: ForecastRunIn,
    request: Request,
    db: Session = Depends(get_db),
    actor: User = Depends(require_roles(*SOURCE_FORECAST_ROLES)),
) -> dict:
    """Hasilkan lalu simpan forecast (baseline + segmen + skenario opsional), dengan audit."""
    try:
        forecast = build_source_revenue_forecast(
            db, payload.source_batch_id, payload.horizon_months
        )
    except SourceForecastError as error:
        raise HTTPException(error.status_code, error.detail) from None

    scenario = None
    if payload.scenario is not None:
        complete_history = [
            float(row["revenue"])
            for row in forecast["monthly_history"]
            if row["observation_status"] == "COMPLETE" and row["revenue"] is not None
        ]
        scenario = build_scenario(
            monthly_history=complete_history,
            horizon_months=payload.horizon_months,
            planned_audience_size=payload.scenario.planned_audience_size,
            assumed_incremental_revenue_per_customer=(
                payload.scenario.assumed_incremental_revenue_per_customer
            ),
        )

    result = {**forecast, "scenario": scenario}
    run = ForecastRun(
        forecast_id=forecast["forecast_id"],
        source_batch_id=payload.source_batch_id,
        horizon_months=payload.horizon_months,
        method_version=forecast["method_version"],
        result=result,
        created_by=actor.id,
    )
    db.add(run)
    db.flush()
    record_audit_event(
        db,
        request_id=request.state.request_id,
        correlation_id=request.state.correlation_id,
        event_type="FORECAST_GENERATED",
        actor_id=actor.id,
        entity_type="forecast_run",
        entity_id=run.id,
        details={
            "forecast_id": forecast["forecast_id"],
            "source_batch_id": payload.source_batch_id,
            "horizon_months": payload.horizon_months,
            "method_version": forecast["method_version"],
            "segments_status": forecast["segments"]["status"],
            "scenario_included": scenario is not None,
            "scenario_label": scenario["label"] if scenario else None,
        },
    )
    db.commit()
    db.refresh(run)
    return {
        "run_id": run.id,
        "forecast_id": run.forecast_id,
        "created_at": run.created_at.isoformat(),
        "result": result,
    }


@router.get("/revenue/runs")
def list_source_forecast_runs(
    limit: int = Query(default=20, ge=1, le=100),
    db: Session = Depends(get_db),
    _: User = Depends(require_roles(*SOURCE_FORECAST_ROLES)),
) -> dict:
    rows = db.execute(
        select(
            ForecastRun.id,
            ForecastRun.forecast_id,
            ForecastRun.source_batch_id,
            ForecastRun.horizon_months,
            ForecastRun.method_version,
            ForecastRun.created_at,
            ForecastRun.result["scenario"].label("scenario_value"),
        )
        .order_by(ForecastRun.id.desc())
        .limit(limit)
    ).all()
    return {
        "empty": len(rows) == 0,
        "runs": [
            {
                "run_id": row.id,
                "forecast_id": row.forecast_id,
                "source_batch_id": row.source_batch_id,
                "horizon_months": row.horizon_months,
                "method_version": row.method_version,
                "created_at": row.created_at.isoformat(),
                "has_scenario": bool(row.scenario_value),
            }
            for row in rows
        ],
    }


@router.get("")
def get_forecasts(
    db: Session = Depends(get_db),
    _: User = Depends(require_roles(*READ_ROLES)),
) -> dict:
    computed = (
        db.query(CampaignMeasurement)
        .filter(CampaignMeasurement.measurement_status == "COMPUTED")
        .count()
    )
    return build_forecast_response(computed_measurements=computed)
