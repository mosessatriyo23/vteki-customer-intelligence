"""Antrean review identitas dan approval Golden (Item #5, FR-IDR-002 & FR-IDR-003).

- Keputusan review memakai `PersistentIdentityRegistry.decide_review_queue_item`
  (merge/keep-separate, audit `identity.review_audit_log`), lalu juga dicatat di
  `gov.audit_event` dengan correlation ID request.
- Approval Golden hanya untuk Golden yang tidak lagi punya kasus review PENDING.
"""

from datetime import datetime, timezone
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Path, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import or_
from sqlalchemy.orm import Session
from starlette.requests import Request

from api.audit import record_audit_event
from api.database import get_db
from api.models import GoldenCustomer, ReviewQueueItem, User
from api.security import require_roles
from api.validation import DBId
from services.data.identity.registry import PersistentIdentityRegistry

router = APIRouter(prefix="/identity", tags=["identity resolution"])
READ_ROLES = ("admin", "operator")
DECIDE_ROLES = ("admin", "operator")
APPROVABLE_GOLDEN_STATUSES = ("PROVISIONAL", "REVIEW_REQUIRED")


class ReviewQueueItemOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    source_batch_id: str
    registry_version: str
    left_source_id: str
    right_source_id: str
    left_golden_id: str | None
    right_golden_id: str | None
    heuristic_score: float
    reason: str
    status: str
    reviewer_id: int | None
    reviewer_note: str | None
    created_at: datetime
    decided_at: datetime | None


class ReviewDecisionIn(BaseModel):
    action: Literal["APPROVE_MERGE", "REJECT_KEEP_SEPARATE"]
    rationale: str = Field(min_length=5, max_length=1000, pattern=r"^[^\x00]*$")


class GoldenApprovalIn(BaseModel):
    rationale: str = Field(min_length=5, max_length=1000, pattern=r"^[^\x00]*$")


@router.get("/review-queue", response_model=list[ReviewQueueItemOut])
def list_review_queue(
    status_filter: str = Query(default="PENDING", alias="status", max_length=24),
    limit: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
    _: User = Depends(require_roles(*READ_ROLES)),
) -> list[ReviewQueueItem]:
    query = db.query(ReviewQueueItem)
    if status_filter != "all":
        query = query.filter(ReviewQueueItem.status == status_filter)
    return query.order_by(ReviewQueueItem.id.asc()).limit(limit).all()


@router.post("/review-queue/{queue_id}/decision", response_model=dict)
def decide_review_item(
    queue_id: DBId,
    payload: ReviewDecisionIn,
    request: Request,
    db: Session = Depends(get_db),
    actor: User = Depends(require_roles(*DECIDE_ROLES)),
) -> dict:
    correlation_id = request.state.correlation_id
    try:
        result = PersistentIdentityRegistry(db).decide_review_queue_item(
            queue_id=queue_id,
            actor_id=actor.id,
            action=payload.action,
            rationale=payload.rationale.strip(),
            correlation_id=correlation_id,
        )
    except ValueError as error:
        db.rollback()
        message = str(error)
        if "not found" in message:
            raise HTTPException(status_code=404, detail="Review queue item not found")
        if "already decided" in message or "idempotency" in message:
            raise HTTPException(status_code=409, detail=message)
        raise HTTPException(status_code=422, detail=message)
    record_audit_event(
        db,
        request_id=request.state.request_id,
        correlation_id=correlation_id,
        event_type="identity.review_decided",
        actor_id=actor.id,
        entity_type="identity_review_queue",
        entity_id=queue_id,
        details={"action": payload.action, "status": result["status"]},
    )
    db.commit()
    return result


@router.post("/golden/{golden_id}/approve", response_model=dict)
def approve_golden_identity(
    golden_id: Annotated[
        str, Path(min_length=1, max_length=36, pattern=r"^[A-Za-z0-9-]+$")
    ],
    payload: GoldenApprovalIn,
    request: Request,
    db: Session = Depends(get_db),
    actor: User = Depends(require_roles(*DECIDE_ROLES)),
) -> dict:
    golden = db.get(GoldenCustomer, golden_id)
    if golden is None:
        raise HTTPException(status_code=404, detail="Golden customer not found")
    if golden.status not in APPROVABLE_GOLDEN_STATUSES:
        raise HTTPException(
            status_code=409,
            detail=f"Golden customer status {golden.status} cannot be approved",
        )
    pending = (
        db.query(ReviewQueueItem.id)
        .filter(
            ReviewQueueItem.status == "PENDING",
            or_(
                ReviewQueueItem.left_golden_id == golden_id,
                ReviewQueueItem.right_golden_id == golden_id,
            ),
        )
        .count()
    )
    if pending:
        raise HTTPException(
            status_code=409,
            detail="Resolve pending identity review cases before approving this Golden ID",
        )
    previous = golden.status
    golden.status = "APPROVED"
    golden.updated_at = datetime.now(timezone.utc)
    record_audit_event(
        db,
        request_id=request.state.request_id,
        correlation_id=request.state.correlation_id,
        event_type="identity.golden_approved",
        actor_id=actor.id,
        entity_type="golden_customer",
        entity_id=golden_id,
        details={
            "previous_status": previous,
            "new_status": "APPROVED",
            "rationale": payload.rationale.strip(),
        },
    )
    db.commit()
    return {
        "golden_customer_id": golden_id,
        "status": "APPROVED",
        "previous_status": previous,
    }
