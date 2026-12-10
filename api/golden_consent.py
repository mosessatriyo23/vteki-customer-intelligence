"""Golden Customer consent for Customer 360 (FR-PCA-001, FR-ELG-002), fail-closed.

Reads `source.consent_events` through the persisted source-to-Golden mapping
(`identity.source_identity_mapping`). Consent rows are scoped to the batch in
which each source ID was mapped (`mapping.source_batch_id`), so consent from an
unrelated ingestion batch is never shown for this Golden customer. Does not use
`VTEKI_DEMO_SYNTHETIC_FEED`.
"""

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Path
from sqlalchemy import and_, or_, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from api.database import get_db
from api.models import GoldenCustomer, SourceIdentityMapping, User
from api.security import require_roles
from services.data.ingestion.source_tables import SOURCE_TABLES
from services.decision.policy.consent_read import evaluate_consent, unavailable_view

router = APIRouter(prefix="/customers/golden", tags=["golden customer 360"])
READ_ROLES = ("admin", "analyst", "campaign_manager", "operator")

# Exact non-PII columns read. scripts/runtime_roles.sql grants these column by
# column (tests/security/test_source_column_grants.py keeps them in sync).
CONSENT_C360_COLUMNS: tuple[str, ...] = (
    "source_consent_id",
    "source_customer_ref",
    "purpose",
    "channel_code",
    "state",
    "captured_at",
    "expires_at",
    "source_batch_id",
)


@router.get("/{golden_id}/consent")
def golden_customer_consent(
    golden_id: str = Path(min_length=1, max_length=36, pattern=r"^[A-Za-z0-9-]+$"),
    db: Session = Depends(get_db),
    _: User = Depends(require_roles(*READ_ROLES)),
) -> dict:
    now = datetime.now(timezone.utc)
    if db.get(GoldenCustomer, golden_id) is None:
        raise HTTPException(status_code=404, detail="Golden customer not found")
    mappings = db.execute(
        select(
            SourceIdentityMapping.source_customer_id,
            SourceIdentityMapping.source_batch_id,
        ).where(SourceIdentityMapping.golden_customer_id == golden_id)
    ).all()
    if not mappings:
        return evaluate_consent([], now)
    table = SOURCE_TABLES["consent_events"]
    columns = [table.c[name] for name in CONSENT_C360_COLUMNS]
    scope = or_(
        *(
            and_(
                table.c.source_customer_ref == source_id,
                table.c.source_batch_id == batch_id,
            )
            for source_id, batch_id in mappings
        )
    )
    try:
        with db.begin_nested():
            rows = [
                dict(row)
                for row in db.execute(select(*columns).where(scope)).mappings()
            ]
    except SQLAlchemyError:
        return unavailable_view(now)
    return evaluate_consent(rows, now)
