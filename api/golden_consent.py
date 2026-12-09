"""Consent Golden Customer untuk Customer 360 (FR-PCA-001, FR-ELG-002), fail-closed.

Membaca `source.consent_events` lewat ID sumber yang terpetakan secara persisten
(`identity.source_identity_mapping`). Tidak memakai `VTEKI_DEMO_SYNTHETIC_FEED`.
"""

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Path
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from api.database import get_db
from api.decision_inputs import SOURCE_COLUMNS_READ
from api.models import GoldenCustomer, SourceIdentityMapping, User
from api.security import require_roles
from services.data.ingestion.source_tables import SOURCE_TABLES
from services.decision.policy.consent_read import evaluate_consent, unavailable_view

router = APIRouter(prefix="/customers/golden", tags=["golden customer 360"])
READ_ROLES = ("admin", "analyst", "campaign_manager", "operator")


@router.get("/{golden_id}/consent")
def golden_customer_consent(
    golden_id: str = Path(min_length=1, max_length=36, pattern=r"^[A-Za-z0-9-]+$"),
    db: Session = Depends(get_db),
    _: User = Depends(require_roles(*READ_ROLES)),
) -> dict:
    now = datetime.now(timezone.utc)
    if db.get(GoldenCustomer, golden_id) is None:
        raise HTTPException(status_code=404, detail="Golden customer not found")
    source_ids = list(
        db.scalars(
            select(SourceIdentityMapping.source_customer_id).where(
                SourceIdentityMapping.golden_customer_id == golden_id
            )
        ).all()
    )
    if not source_ids:
        return evaluate_consent([], now)
    table = SOURCE_TABLES["consent_events"]
    columns = [table.c[name] for name in SOURCE_COLUMNS_READ["consent_events"]]
    try:
        with db.begin_nested():
            rows = [
                dict(row)
                for row in db.execute(
                    select(*columns).where(table.c.source_customer_ref.in_(source_ids))
                ).mappings()
            ]
    except SQLAlchemyError:
        return unavailable_view(now)
    return evaluate_consent(rows, now)
