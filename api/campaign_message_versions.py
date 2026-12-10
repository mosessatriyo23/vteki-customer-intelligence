"""Versi pesan campaign: draf template, edit manual, tolak, dan setujui per versi.

Aturan (FRD FR-NDG-002/003, G-05/G-06):
- Versi hanya boleh dibuat, diedit, ditolak, atau disetujui saat campaign berstatus Draft.
  Setelah diajukan (PendingApproval) isi pesan terkunci.
- Setiap body diperiksa ulang: panjang, karakter terlarang, dan Safety Scanner dengan
  pagu diskon aksi. Gagal = 409 (aturan konten, bukan validasi skema) dan tidak
  ada baris yang dibuat.
- Pemisahan tugas: pembuat versi tidak boleh menyetujui versinya sendiri (409).
- Hanya versi terbaru yang boleh disetujui. Status hanya berpindah dari GENERATED_DRAFT.
- Body tidak pernah diubah setelah baris dibuat (dijaga juga oleh trigger PostgreSQL).
"""

from datetime import datetime, timezone
from typing import Any, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session
from starlette.requests import Request

from api.audit import record_audit_event
from api.campaign_nudge import MANAGE_ROLES, build_preview
from api.database import get_db
from api.decision_inputs import load_approved_customer_golden_refs
from api.models import Campaign, CampaignMessageVersion, Customer, NBADecision, User
from api.security import require_roles
from api.validation import DBId
from services.decision.nudge.generator import STATUS_GENERATED_DRAFT
from services.decision.nudge.versioning import BodyCheck, check_message_body

router = APIRouter(prefix="/campaigns", tags=["campaign message versions"])
READ_ROLES = ("admin", "analyst", "campaign_manager")

STATUS_APPROVED = "APPROVED"
STATUS_REJECTED = "REJECTED"
SOURCE_TEMPLATE = "TEMPLATE"
SOURCE_MANUAL = "MANUAL"
CAMPAIGN_EDITABLE_STATUS = "Draft"


class MessageVersionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    campaign_id: int
    version_no: int
    source: str
    action_id: Optional[str]
    channel: str
    target_customer_ref: Optional[str]
    body: str
    status: str
    variables_used: dict[str, Any]
    created_by: Optional[int]
    created_at: datetime
    reviewed_by: Optional[int]
    reviewed_at: Optional[datetime]
    review_reason: Optional[str]


class ManualVersionIn(BaseModel):
    body: str = Field(min_length=5, max_length=1000, pattern=r"^[^\x00]*$")


class RejectVersionIn(BaseModel):
    reason: str = Field(min_length=5, max_length=1000, pattern=r"^[^\x00]*$")


def _campaign(db: Session, campaign_id: int) -> Campaign:
    campaign = db.get(Campaign, campaign_id)
    if campaign is None:
        raise HTTPException(status_code=404, detail="Campaign not found")
    return campaign


def _require_editable(campaign: Campaign) -> None:
    if campaign.status != CAMPAIGN_EDITABLE_STATUS:
        raise HTTPException(
            status_code=409,
            detail="Versi pesan hanya dapat diubah saat kampanye berstatus Draft",
        )


def latest_version(db: Session, campaign_id: int) -> CampaignMessageVersion | None:
    return (
        db.query(CampaignMessageVersion)
        .filter(CampaignMessageVersion.campaign_id == campaign_id)
        .order_by(CampaignMessageVersion.version_no.desc())
        .first()
    )


def _version(db: Session, campaign_id: int, version_id: int) -> CampaignMessageVersion:
    row = db.get(CampaignMessageVersion, version_id)
    if row is None or row.campaign_id != campaign_id:
        raise HTTPException(status_code=404, detail="Message version not found")
    return row


def _scope_for(db: Session, campaign: Campaign) -> str | None:
    """Versi untuk campaign satu target dikunci ke Golden ID target yang sudah disetujui."""
    if campaign.target_customer_id is None:
        return None
    customer = db.get(Customer, campaign.target_customer_id)
    ref = load_approved_customer_golden_refs(db, [customer] if customer else []).get(
        campaign.target_customer_id
    )
    if ref is None:
        raise HTTPException(
            status_code=409, detail="Golden ID pelanggan target belum disetujui"
        )
    return ref


def _action_for(db: Session, campaign: Campaign) -> str | None:
    if campaign.nba_decision_id is None:
        return None
    decision = db.get(NBADecision, campaign.nba_decision_id)
    if decision is None:
        return None
    return decision.selected_action or decision.recommended_action


def _body_check_detail(check: BodyCheck) -> str:
    """String detail (documented 409 schema): reason code first, then rules."""
    parts = [check.reason]
    if check.rule_ids:
        parts.append("rules=" + ",".join(check.rule_ids))
    if check.escalation:
        parts.append("escalation=" + check.escalation)
    return "; ".join(parts)


def _insert_version(
    db: Session,
    request: Request,
    campaign: Campaign,
    actor: User,
    *,
    source: str,
    body: str,
    action_id: str | None,
    scope: str | None,
    variables_used: dict[str, Any],
) -> CampaignMessageVersion:
    check = check_message_body(body, action_id)
    if not check.ok:
        raise HTTPException(status_code=409, detail=_body_check_detail(check))
    number = (
        db.query(CampaignMessageVersion.version_no)
        .filter(CampaignMessageVersion.campaign_id == campaign.id)
        .order_by(CampaignMessageVersion.version_no.desc())
        .first()
    )
    row = CampaignMessageVersion(
        campaign_id=campaign.id,
        version_no=(number[0] + 1) if number else 1,
        source=source,
        action_id=action_id,
        channel=campaign.channel,
        target_customer_ref=scope,
        body=body.strip(),
        status=STATUS_GENERATED_DRAFT,
        variables_used=dict(variables_used),
        created_by=actor.id,
        created_at=datetime.now(timezone.utc),
        correlation_id=campaign.correlation_id or request.state.correlation_id,
    )
    db.add(row)
    db.flush()
    campaign.message_draft = (
        row.body
    )  # mirror untuk tampilan lama; sumber kebenaran = versi
    record_audit_event(
        db,
        request_id=request.state.request_id,
        correlation_id=row.correlation_id or request.state.correlation_id,
        event_type="campaign.message_version_created",
        actor_id=actor.id,
        entity_type="campaign",
        entity_id=campaign.id,
        details={
            "version_id": row.id,
            "version_no": row.version_no,
            "source": source,
            "status": row.status,
            "action_id": action_id,
        },
    )
    return row


@router.get("/{campaign_id}/message-versions", response_model=list[MessageVersionOut])
def list_message_versions(
    campaign_id: DBId,
    db: Session = Depends(get_db),
    _: User = Depends(require_roles(*READ_ROLES)),
) -> list[CampaignMessageVersion]:
    _campaign(db, campaign_id)
    return (
        db.query(CampaignMessageVersion)
        .filter(CampaignMessageVersion.campaign_id == campaign_id)
        .order_by(CampaignMessageVersion.version_no.desc())
        .all()
    )


@router.post("/{campaign_id}/nudge-draft")
def save_campaign_nudge(
    campaign_id: DBId,
    request: Request,
    db: Session = Depends(get_db),
    actor: User = Depends(require_roles(*MANAGE_ROLES)),
) -> dict[str, Any]:
    """Simpan draf template sebagai versi GENERATED_DRAFT (belum disetujui)."""
    campaign = _campaign(db, campaign_id)
    if campaign.status != CAMPAIGN_EDITABLE_STATUS:
        raise HTTPException(
            status_code=409, detail="Only draft campaigns can receive a nudge draft"
        )
    preview = build_preview(db, campaign)
    if preview["status"] != STATUS_GENERATED_DRAFT:
        # Keep the documented string detail; the full blocked preview is
        # available from /nudge-preview.
        raise HTTPException(
            status_code=409,
            detail=f"Nudge draft blocked: {preview.get('reason') or preview['status']}",
        )
    row = _insert_version(
        db,
        request,
        campaign,
        actor,
        source=SOURCE_TEMPLATE,
        body=preview["body"],
        action_id=preview["action_id"],
        scope=_scope_for(db, campaign),
        variables_used=preview["variables_used"],
    )
    record_audit_event(
        db,
        request_id=request.state.request_id,
        correlation_id=campaign.correlation_id or request.state.correlation_id,
        event_type="campaign.nudge_drafted",
        actor_id=actor.id,
        entity_type="campaign",
        entity_id=campaign.id,
        details={
            "action_id": preview["action_id"],
            "channel": preview["channel"],
            "variables_used": sorted(preview["variables_used"]),
            "generator": preview["generator"],
            "version_id": row.id,
        },
    )
    db.commit()
    return {
        **preview,
        "saved": True,
        "campaign_status": campaign.status,
        "version_id": row.id,
    }


@router.post(
    "/{campaign_id}/message-versions",
    response_model=MessageVersionOut,
    status_code=201,
)
def create_manual_version(
    campaign_id: DBId,
    payload: ManualVersionIn,
    request: Request,
    db: Session = Depends(get_db),
    actor: User = Depends(require_roles(*MANAGE_ROLES)),
) -> CampaignMessageVersion:
    """Versi manual (mis. kampanye segmen tanpa template). Tetap wajib lolos scanner dan disetujui."""
    campaign = _campaign(db, campaign_id)
    _require_editable(campaign)
    row = _insert_version(
        db,
        request,
        campaign,
        actor,
        source=SOURCE_MANUAL,
        body=payload.body,
        action_id=_action_for(db, campaign),
        scope=_scope_for(db, campaign),
        variables_used={},
    )
    db.commit()
    db.refresh(row)
    return row


@router.post(
    "/{campaign_id}/message-versions/{version_id}/edit",
    response_model=MessageVersionOut,
    status_code=201,
)
def edit_message_version(
    campaign_id: DBId,
    version_id: DBId,
    payload: ManualVersionIn,
    request: Request,
    db: Session = Depends(get_db),
    actor: User = Depends(require_roles(*MANAGE_ROLES)),
) -> CampaignMessageVersion:
    """Edit = versi baru (n+1) berstatus GENERATED_DRAFT; versi lama tetap utuh."""
    campaign = _campaign(db, campaign_id)
    _require_editable(campaign)
    base = _version(db, campaign_id, version_id)
    newest = latest_version(db, campaign_id)
    if newest is None or newest.id != base.id:
        raise HTTPException(
            status_code=409, detail="Hanya versi terbaru yang dapat diedit"
        )
    row = _insert_version(
        db,
        request,
        campaign,
        actor,
        source=SOURCE_MANUAL,
        body=payload.body,
        action_id=base.action_id,
        scope=base.target_customer_ref,
        variables_used={},
    )
    db.commit()
    db.refresh(row)
    return row


@router.post(
    "/{campaign_id}/message-versions/{version_id}/reject",
    response_model=MessageVersionOut,
)
def reject_message_version(
    campaign_id: DBId,
    version_id: DBId,
    payload: RejectVersionIn,
    request: Request,
    db: Session = Depends(get_db),
    actor: User = Depends(require_roles(*MANAGE_ROLES)),
) -> CampaignMessageVersion:
    """Tolak versi (alasan wajib). Pembuat boleh menolak drafnya sendiri."""
    campaign = _campaign(db, campaign_id)
    _require_editable(campaign)
    row = _version(db, campaign_id, version_id)
    if row.status != STATUS_GENERATED_DRAFT:
        raise HTTPException(
            status_code=409, detail="Only generated drafts can be rejected"
        )
    row.status = STATUS_REJECTED
    row.reviewed_by = actor.id
    row.reviewed_at = datetime.now(timezone.utc)
    row.review_reason = payload.reason.strip()
    record_audit_event(
        db,
        request_id=request.state.request_id,
        correlation_id=row.correlation_id or request.state.correlation_id,
        event_type="campaign.message_version_rejected",
        actor_id=actor.id,
        entity_type="campaign",
        entity_id=campaign.id,
        details={
            "version_id": row.id,
            "version_no": row.version_no,
            "reason": row.review_reason,
        },
    )
    db.commit()
    db.refresh(row)
    return row


@router.post(
    "/{campaign_id}/message-versions/{version_id}/approve",
    response_model=MessageVersionOut,
)
def approve_message_version(
    campaign_id: DBId,
    version_id: DBId,
    request: Request,
    db: Session = Depends(get_db),
    actor: User = Depends(require_roles(*MANAGE_ROLES)),
) -> CampaignMessageVersion:
    """Setujui versi terbaru. Pembuat versi tidak boleh menyetujui versinya sendiri."""
    campaign = _campaign(db, campaign_id)
    _require_editable(campaign)
    row = _version(db, campaign_id, version_id)
    newest = latest_version(db, campaign_id)
    if newest is None or newest.id != row.id:
        raise HTTPException(
            status_code=409, detail="Hanya versi terbaru yang dapat disetujui"
        )
    if row.status != STATUS_GENERATED_DRAFT:
        raise HTTPException(
            status_code=409, detail="Only generated drafts can be approved"
        )
    if row.created_by is None:
        raise HTTPException(
            status_code=409,
            detail="Pembuat versi pesan tidak tercatat; persetujuan tidak dapat diverifikasi",
        )
    if row.created_by == actor.id:
        raise HTTPException(
            status_code=409,
            detail="Pembuat versi pesan tidak boleh menyetujui versinya sendiri",
        )
    recheck = check_message_body(row.body, row.action_id)
    if not recheck.ok:
        raise HTTPException(status_code=409, detail=_body_check_detail(recheck))
    row.status = STATUS_APPROVED
    row.reviewed_by = actor.id
    row.reviewed_at = datetime.now(timezone.utc)
    record_audit_event(
        db,
        request_id=request.state.request_id,
        correlation_id=row.correlation_id or request.state.correlation_id,
        event_type="campaign.message_version_approved",
        actor_id=actor.id,
        entity_type="campaign",
        entity_id=campaign.id,
        details={
            "version_id": row.id,
            "version_no": row.version_no,
            "source": row.source,
        },
    )
    db.commit()
    db.refresh(row)
    return row
