"""Personalized nudge draft for a campaign (FR-NDG, ADR-11): template only, no LLM.

The draft is always rebuilt on the server from real DB inputs: the campaign's NBA
action, K-10 consent (fail-closed), source CRM/branch facts, and catalogue
suitability. Clients never send message text. Saving only stores the draft on a
Draft campaign; release still needs the existing human campaign approval.
"""

from datetime import datetime, timedelta, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from starlette.requests import Request

from api.audit import record_audit_event
from api.customer_prediction import latest_prediction
from api.database import get_db
from api.decision_inputs import (
    load_approved_customer_golden_refs,
    load_campaign_fact_package,
    load_customer_consent_doc,
    load_product_suitability,
)
from api.models import Campaign, Customer, NBADecision, User
from api.security import require_roles
from api.validation import DBId
from services.decision.nudge.generator import (
    STATUS_GENERATED_DRAFT,
    TEMPLATES,
    generate_nudge,
    required_facts,
)
from services.decision.policy.suppression import CustomerConsent, is_opted_out
from services.decision.simulator.channel_sim import normalize_channel

router = APIRouter(prefix="/campaigns", tags=["campaign builder"])
MANAGE_ROLES = ("admin", "campaign_manager")

# K-08 default conversion window; same rule as worker.tasks.campaign_execution.
CONVERSION_WINDOW_DAYS = 30
_ID_MONTHS = (
    "Januari",
    "Februari",
    "Maret",
    "April",
    "Mei",
    "Juni",
    "Juli",
    "Agustus",
    "September",
    "Oktober",
    "November",
    "Desember",
)

NO_TARGET_CUSTOMER = "NO_TARGET_CUSTOMER"
NO_NBA_DECISION = "NO_NBA_DECISION"
NO_PROMOTION_ACTION = "NO_PROMOTION_ACTION"
IDENTITY_NOT_APPROVED = "IDENTITY_NOT_APPROVED"
CONSENT_UNAVAILABLE = "CONSENT_UNAVAILABLE"
CHANNEL_NOT_CONSENTED = "CHANNEL_NOT_CONSENTED"
CATALOGUE_UNAVAILABLE = "CATALOGUE_UNAVAILABLE"
ACTION_NOT_SUITABLE = "ACTION_NOT_SUITABLE"


def _offer_validity(moment: datetime) -> str:
    end = moment + timedelta(days=CONVERSION_WINDOW_DAYS)
    return f"{end.day} {_ID_MONTHS[end.month - 1]} {end.year}"


def _blocked(base: dict[str, Any], reason: str, detail: str) -> dict[str, Any]:
    return {**base, "status": "BLOCKED", "reason": reason, "detail": detail}


def build_preview(db: Session, campaign: Campaign) -> dict[str, Any]:
    channel = normalize_channel(campaign.channel)
    base: dict[str, Any] = {
        "campaign_id": campaign.id,
        "channel": channel,
        "action_id": None,
        "golden_customer_id": None,
        "body": None,
        "variables_used": {},
        "missing_facts": [],
        "violations": [],
        "inputs": {},
        "requires_human_approval": True,
        "generator": "template-whitelist (no LLM)",
    }
    if campaign.nba_decision_id is None:
        return _blocked(base, NO_NBA_DECISION, "Kampanye tidak terhubung ke NBA.")
    decision = db.get(NBADecision, campaign.nba_decision_id)
    if decision is None:
        return _blocked(base, NO_NBA_DECISION, "Keputusan NBA tidak ditemukan.")
    action_id = decision.selected_action or decision.recommended_action
    base["action_id"] = action_id
    if action_id not in TEMPLATES:
        return _blocked(
            base, NO_PROMOTION_ACTION, f"Aksi {action_id} tidak punya template pesan."
        )
    if campaign.target_customer_id is None:
        return _blocked(base, NO_TARGET_CUSTOMER, "Kampanye tidak punya target.")
    customer = db.get(Customer, campaign.target_customer_id)
    refs = load_approved_customer_golden_refs(db, [customer] if customer else [])
    golden_ref = refs.get(campaign.target_customer_id)
    if golden_ref is None:
        return _blocked(
            base, IDENTITY_NOT_APPROVED, "Golden ID pelanggan belum disetujui."
        )
    base["golden_customer_id"] = golden_ref

    now = datetime.now(timezone.utc)
    consent_doc = load_customer_consent_doc(db, golden_ref=golden_ref, cutoff=now)
    suitability = load_product_suitability(db, golden_ref=golden_ref)
    facts = load_campaign_fact_package(
        db, golden_ref=golden_ref, offer_validity=_offer_validity(now)
    )
    prediction = latest_prediction(db, golden_ref, now=now)
    base["inputs"] = {
        "consent": "available" if consent_doc is not None else "unavailable",
        "catalogue": "available" if suitability is not None else "unavailable",
        "catalogue_is_simulated": bool(suitability and suitability.is_simulated),
        "facts_available": sorted(facts),
        "facts_required": required_facts(action_id),
        "preferred_branch": facts.get("preferred_branch"),
        "clv_tier_frd": prediction.get("clv_tier_frd"),
        "prediction_status": prediction["status"],
        "prediction_reason": prediction.get("reason"),
    }
    if consent_doc is None:
        return _blocked(
            base, CONSENT_UNAVAILABLE, "Data consent K-10 tidak tersedia (fail-closed)."
        )
    if is_opted_out(CustomerConsent.from_k10(consent_doc, now=now), channel):
        return _blocked(base, CHANNEL_NOT_CONSENTED, f"Tidak ada izin kanal {channel}.")
    if suitability is None:
        return _blocked(base, CATALOGUE_UNAVAILABLE, "Katalog belum tersambung.")
    if action_id in suitability.unsuitable_action_ids or (
        suitability.available_action_ids
        and action_id not in suitability.available_action_ids
    ):
        return _blocked(
            base, ACTION_NOT_SUITABLE, "Katalog aktif tidak mendukung aksi ini."
        )

    draft = generate_nudge(golden_ref, action_id, channel, facts)
    return {
        **base,
        "status": draft.status,
        "reason": None if draft.status == STATUS_GENERATED_DRAFT else draft.status,
        "detail": draft.reason,
        "body": draft.body or None,
        "variables_used": dict(draft.variables_used),
        "missing_facts": list(draft.missing_facts),
        "violations": [
            {"rule_id": item.rule_id, "description": item.description}
            for item in draft.violations
        ],
        "escalation": draft.escalation,
    }


def _campaign(db: Session, campaign_id: int) -> Campaign:
    campaign = db.get(Campaign, campaign_id)
    if campaign is None:
        raise HTTPException(status_code=404, detail="Campaign not found")
    return campaign


@router.post("/{campaign_id}/nudge-preview")
def preview_campaign_nudge(
    campaign_id: DBId,
    db: Session = Depends(get_db),
    _: User = Depends(require_roles(*MANAGE_ROLES)),
) -> dict[str, Any]:
    return build_preview(db, _campaign(db, campaign_id))


@router.post("/{campaign_id}/nudge-draft")
def save_campaign_nudge(
    campaign_id: DBId,
    request: Request,
    db: Session = Depends(get_db),
    actor: User = Depends(require_roles(*MANAGE_ROLES)),
) -> dict[str, Any]:
    campaign = _campaign(db, campaign_id)
    if campaign.status != "Draft":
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
    campaign.message_draft = preview["body"]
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
        },
    )
    db.commit()
    return {**preview, "saved": True, "campaign_status": campaign.status}
