"""Revenue forecasting endpoint (Iterasi 2). Proyeksi hanya asumsi sampai outcome ada."""

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from api.database import get_db
from api.models import CampaignMeasurement, User
from api.security import require_roles

router = APIRouter(prefix="/forecasts", tags=["revenue forecasting"])
READ_ROLES = ("admin", "analyst", "campaign_manager", "operator")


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
