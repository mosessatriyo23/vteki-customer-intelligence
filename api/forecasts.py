"""Revenue forecasting endpoint (Iterasi 2). Proyeksi hanya asumsi sampai outcome ada."""

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from api.database import get_db
from api.models import CampaignMeasurement, User
from api.security import require_roles
from api.source_revenue import SourceForecastError, build_source_revenue_forecast

router = APIRouter(prefix="/forecasts", tags=["revenue forecasting"])
READ_ROLES = ("admin", "analyst", "campaign_manager", "operator")
# FRD 4.2: forecasting is readable by analysts/finance, campaign and management
# personas; LP/RM (operator) has no forecast access.
SOURCE_FORECAST_ROLES = ("admin", "analyst", "campaign_manager")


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
