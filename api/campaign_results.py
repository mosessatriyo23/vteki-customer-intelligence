"""Outcome nyata dan hasil kampanye (Item #8, FR-ATR-001/002, FR-EXP-002).

- POST /campaigns/{id}/outcomes: mencatat konversi nyata setelah kampanye diluncurkan.
- GET  /campaigns/{id}/results: atribusi OBSERVED (last-touch) dari kontak tersimpan.

Blok incremental TIDAK dihitung di sini: kelompok kontrol (holdout) belum tercatat di
database, sehingga efek kausal tidak bisa diestimasi. Status dinyatakan UNAVAILABLE.
"""

from datetime import datetime
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field, field_validator
from sqlalchemy.orm import Session

from api.audit import record_audit_event
from api.database import get_db
from api.models import Campaign, CampaignContactHistory, CampaignOutcome, User
from api.security import require_roles
from api.validation import DBId
from services.decision.attribution.touchpoint import (
    DEFAULT_CONVERSION_WINDOW_DAYS,
    Touchpoint,
    attribute_conversions,
)
from services.decision.measurement.uplift import (
    CONVERSION_TYPES,
    REPORTING_NOTE,
    Outcome,
    RefundEvent,
)

router = APIRouter(prefix="/campaigns", tags=["campaign results"])
RECORD_ROLES = ("admin", "analyst")
READ_ROLES = ("admin", "analyst", "campaign_manager")
LIVE_STATUSES = ("Active", "Completed")
MAX_BATCH = 500

INCREMENTAL_UNAVAILABLE = (
    "Kelompok kontrol (holdout) belum tercatat di database, sehingga efek incremental "
    "tidak dapat diestimasi. Angka observed tidak boleh dibaca sebagai dampak kampanye."
)


class OutcomeIn(BaseModel):
    outcome_id: str = Field(min_length=1, max_length=128, pattern=r"^[^\x00]*$")
    customer_ref: str = Field(min_length=1, max_length=36, pattern=r"^[A-Za-z0-9-]+$")
    conversion_type: Literal["BOOKING", "PURCHASE", "MEMBERSHIP_RENEWAL", "UPGRADE"]
    occurred_at: datetime
    gross_revenue: float = Field(ge=0, le=1_000_000_000, allow_inf_nan=False)
    refund_amount: float = Field(
        default=0.0, ge=0, le=1_000_000_000, allow_inf_nan=False
    )

    @field_validator("occurred_at")
    @classmethod
    def must_be_timezone_aware(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError(
                "occurred_at harus menyertakan zona waktu (ISO-8601 dengan offset)"
            )
        return value


class OutcomeBatchIn(BaseModel):
    outcomes: list[OutcomeIn] = Field(min_length=1, max_length=MAX_BATCH)


def _campaign(db: Session, campaign_id: int) -> Campaign:
    campaign = db.get(Campaign, campaign_id)
    if campaign is None:
        raise HTTPException(status_code=404, detail="Campaign not found")
    return campaign


@router.post("/{campaign_id}/outcomes", status_code=201)
def record_campaign_outcomes(
    campaign_id: DBId,
    payload: OutcomeBatchIn,
    request: Request,
    db: Session = Depends(get_db),
    actor: User = Depends(require_roles(*RECORD_ROLES)),
) -> dict[str, Any]:
    campaign = _campaign(db, campaign_id)
    if campaign.status not in LIVE_STATUSES:
        raise HTTPException(
            status_code=409,
            detail="Outcome hanya dapat dicatat setelah kampanye diluncurkan",
        )
    # A rule across two fields cannot be expressed in the OpenAPI schema, so this
    # is a business conflict (409), not a schema error (422).
    if any(item.refund_amount > item.gross_revenue for item in payload.outcomes):
        raise HTTPException(
            status_code=409, detail="refund_amount tidak boleh melebihi gross_revenue"
        )
    incoming_ids = [item.outcome_id for item in payload.outcomes]
    existing = {
        row[0]
        for row in db.query(CampaignOutcome.outcome_id).filter(
            CampaignOutcome.outcome_id.in_(incoming_ids)
        )
    }
    seen: set[str] = set()
    inserted = 0
    duplicates = 0
    for item in payload.outcomes:
        if item.outcome_id in existing or item.outcome_id in seen:
            duplicates += 1
            continue
        seen.add(item.outcome_id)
        db.add(
            CampaignOutcome(
                outcome_id=item.outcome_id,
                campaign_id=campaign.id,
                customer_ref=item.customer_ref,
                conversion_type=item.conversion_type,
                occurred_at=item.occurred_at,
                gross_revenue=item.gross_revenue,
                refund_amount=item.refund_amount,
                recorded_by=actor.id,
            )
        )
        inserted += 1
    record_audit_event(
        db,
        request_id=request.state.request_id,
        correlation_id=campaign.correlation_id or request.state.correlation_id,
        event_type="OUTCOME_RECORDED",
        actor_id=actor.id,
        entity_type="campaign",
        entity_id=campaign.id,
        details={"inserted": inserted, "duplicates_skipped": duplicates},
    )
    db.commit()
    return {
        "campaign_id": campaign.id,
        "inserted": inserted,
        "duplicates_skipped": duplicates,
    }


@router.get("/{campaign_id}/results")
def campaign_results(
    campaign_id: DBId,
    db: Session = Depends(get_db),
    _: User = Depends(require_roles(*READ_ROLES)),
) -> dict[str, Any]:
    campaign = _campaign(db, campaign_id)
    rows = (
        db.query(CampaignOutcome)
        .filter(CampaignOutcome.campaign_id == campaign.id)
        .all()
    )
    contacts = (
        db.query(CampaignContactHistory)
        .filter(CampaignContactHistory.campaign_id == campaign.id)
        .all()
    )
    touchpoints = [
        Touchpoint(
            customer_id=contact.customer_ref,
            campaign_id=str(campaign.id),
            action_id=contact.action_id,
            channel=contact.channel,
            touched_at=contact.sent_at,
            delivery_id=str(contact.id),
        )
        for contact in contacts
    ]
    base: dict[str, Any] = {
        "campaign_id": campaign.id,
        "campaign_status": campaign.status,
        "touchpoints_recorded": len(touchpoints),
        "incremental": {"status": "UNAVAILABLE", "reason": INCREMENTAL_UNAVAILABLE},
        "reporting_note": REPORTING_NOTE,
    }
    if not rows:
        return {
            **base,
            "status": "AWAITING_OUTCOMES",
            "observed": None,
            "reason": "Belum ada outcome nyata yang dicatat untuk kampanye ini.",
        }

    outcomes = [
        Outcome(
            outcome_id=row.outcome_id,
            customer_id=row.customer_ref,
            conversion_type=row.conversion_type,
            occurred_at=row.occurred_at,
            gross_revenue=row.gross_revenue,
            refunds=(
                (RefundEvent(amount=row.refund_amount, refunded_at=row.occurred_at),)
                if row.refund_amount > 0
                else ()
            ),
        )
        for row in rows
    ]
    report = attribute_conversions(
        outcomes, touchpoints, conversion_window_days=DEFAULT_CONVERSION_WINDOW_DAYS
    )
    gross = sum(row.gross_revenue for row in rows)
    refunds = sum(row.refund_amount for row in rows)
    return {
        **base,
        "status": "OBSERVED_ONLY",
        "observed": {
            "label": "Teramati (bukan dampak)",
            "conversions": len(rows),
            "conversion_types_allowed": sorted(CONVERSION_TYPES),
            "gross_revenue": gross,
            "refund_adjusted_revenue": gross - refunds,
            "attribution_model": "LAST_TOUCH",
            "attributed_conversions": report.n_attributed,
            "unattributed_conversions": report.n_unattributed,
            "attribution_conflicts": len(report.conflicts),
            "conversions_by_campaign": report.conversions_by_campaign(),
            "attribution_limitation": (
                "Atribusi adalah konvensi pelaporan, bukan klaim kausal."
            ),
        },
    }
