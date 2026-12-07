import csv
import os
from datetime import datetime
from functools import lru_cache
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from pydantic import BaseModel, ConfigDict, EmailStr, Field
from sqlalchemy.orm import Session
from starlette.requests import Request

from api.audit import record_audit_event
from api.database import get_db
from api.models import (
    AuditEvent,
    Customer,
    CustomerFeature,
    DecisionTrace,
    GoldenCustomer,
    ProfileSnapshot,
    SourceIdentityMapping,
    User,
)
from api.security import require_roles
from api.validation import DBId, email_field

router = APIRouter(prefix="/customers", tags=["customer 360"])


class CustomerResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    customer_code: str
    full_name: str
    email: EmailStr
    segment: str
    ltv: float | None
    churn_risk: str | None
    next_best_action: str | None
    golden_customer_id: str | None
    created_at: datetime


class CustomerCreate(BaseModel):
    customer_code: str = Field(min_length=1, max_length=64, pattern=r"^[^\x00]*$")
    full_name: str = Field(min_length=1, max_length=128, pattern=r"^[^\x00]*$")
    email: EmailStr = email_field()
    segment: str = Field(min_length=1, max_length=64, pattern=r"^[^\x00]*$")


class GoldenIdentityLinkRequest(BaseModel):
    golden_customer_id: str = Field(
        min_length=36, max_length=36, pattern=r"^[0-9a-fA-F-]{36}$"
    )


def _escape_like(value: str) -> str:
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


@router.get("", response_model=list[CustomerResponse])
def list_customers(
    q: str | None = Query(default=None, max_length=128, pattern=r"^[^\x00]*$"),
    segment: str | None = Query(default=None, max_length=64, pattern=r"^[^\x00]*$"),
    churn_risk: str | None = Query(default=None, max_length=32, pattern=r"^[^\x00]*$"),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0, le=2_147_483_647),
    exclude_synthetic: bool | None = Query(default=None),
    db: Session = Depends(get_db),
    _: User = Depends(
        require_roles("admin", "analyst", "campaign_manager", "operator")
    ),
) -> list[Customer]:
    is_production = (
        os.getenv("VERCEL") == "1"
        or os.getenv("APP_ENV", "").strip().lower() == "production"
    )
    should_exclude_synthetic = (
        is_production if exclude_synthetic is None else exclude_synthetic
    )
    query = db.query(Customer).filter(Customer.is_demo.is_(False))
    if should_exclude_synthetic:
        query = query.filter(
            ~Customer.customer_code.ilike("SINTETIS%"),
            ~Customer.full_name.ilike("SINTETIS%"),
            ~Customer.segment.ilike("SINTETIS%"),
        )
    cleaned_q = q.strip() if q else ""
    if cleaned_q:
        search_pattern = f"%{_escape_like(cleaned_q)}%"
        search_clause = (
            (Customer.full_name.ilike(search_pattern, escape="\\"))
            | (Customer.customer_code.ilike(search_pattern, escape="\\"))
            | (Customer.email.ilike(search_pattern, escape="\\"))
            | (Customer.golden_customer_id.ilike(search_pattern, escape="\\"))
        )
        if cleaned_q.isdigit():
            numeric_id = int(cleaned_q)
            if 1 <= numeric_id <= 2_147_483_647:
                search_clause = search_clause | (Customer.id == numeric_id)
        query = query.filter(search_clause)
    cleaned_segment = segment.strip() if segment else ""
    if cleaned_segment:
        query = query.filter(Customer.segment == cleaned_segment)
    cleaned_churn_risk = churn_risk.strip() if churn_risk else ""
    if cleaned_churn_risk:
        query = query.filter(Customer.churn_risk == cleaned_churn_risk)
    return query.order_by(Customer.id.desc()).offset(offset).limit(limit).all()


FIXTURE_CUSTOMERS_PATH = (
    Path(__file__).resolve().parent.parent
    / "fixtures"
    / "intg_v1"
    / "crm_customers.csv"
)
FIXTURE_SAMPLE_LIMIT = 100


class FixtureCustomerItem(BaseModel):
    crm_customer_id: str
    full_name: str
    segment: str
    city: str | None = None
    preferred_branch_code: str | None = None
    status: str | None = None
    join_date: str | None = None
    ltv: float | None = None
    churn_risk: str | None = None
    next_best_action: str | None = None


class FixtureCustomerPageResponse(BaseModel):
    total: int
    catalog_total: int
    source_total: int = 0
    offset: int
    limit: int
    segments: list[str]
    items: list[FixtureCustomerItem]


@lru_cache(maxsize=1)
def _load_fixture_customers_bundle() -> tuple[tuple[FixtureCustomerItem, ...], int]:
    if not FIXTURE_CUSTOMERS_PATH.is_file():
        return (), 0
    seen_ids: set[str] = set()
    items: list[FixtureCustomerItem] = []
    source_total = 0
    with FIXTURE_CUSTOMERS_PATH.open("r", encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        for row in reader:
            source_total += 1
            if len(items) >= FIXTURE_SAMPLE_LIMIT:
                continue
            cid = (row.get("crm_customer_id") or "").strip()
            name = (row.get("full_name") or "").strip()
            if not cid or not name or cid in seen_ids:
                continue
            seen_ids.add(cid)
            tier = (row.get("membership_tier") or "").strip().upper() or "REGULAR"
            items.append(
                FixtureCustomerItem(
                    crm_customer_id=cid,
                    full_name=name,
                    segment=tier,
                    city=(row.get("city") or "").strip() or None,
                    preferred_branch_code=(
                        row.get("preferred_branch_code") or ""
                    ).strip()
                    or None,
                    status=(row.get("status") or "").strip() or None,
                    join_date=(row.get("join_date") or "").strip() or None,
                    ltv=None,
                    churn_risk=None,
                    next_best_action=None,
                )
            )
    return tuple(items), source_total


def _load_fixture_customers_100() -> tuple[FixtureCustomerItem, ...]:
    catalog, _ = _load_fixture_customers_bundle()
    return catalog


def _ensure_fixture_customers_available() -> None:
    is_production = (
        os.getenv("VERCEL") == "1"
        or os.getenv("APP_ENV", "").strip().lower() == "production"
    )
    if is_production:
        raise HTTPException(status_code=404, detail="Customer not found")


@router.get("/fixture-sample", response_model=FixtureCustomerPageResponse)
def list_fixture_customers_sample(
    q: str | None = Query(default=None, max_length=128, pattern=r"^[^\x00]*$"),
    segment: str | None = Query(default=None, max_length=64, pattern=r"^[^\x00]*$"),
    limit: int = Query(default=10, ge=1, le=100),
    offset: int = Query(default=0, ge=0, le=100),
    _: User = Depends(
        require_roles("admin", "analyst", "campaign_manager", "operator")
    ),
) -> FixtureCustomerPageResponse:
    _ensure_fixture_customers_available()
    catalog, source_total = _load_fixture_customers_bundle()
    segments = sorted({item.segment for item in catalog})
    filtered = list(catalog)
    cleaned_q = q.strip().lower() if q else ""
    if cleaned_q:
        filtered = [
            item
            for item in filtered
            if cleaned_q in item.full_name.lower()
            or cleaned_q in item.crm_customer_id.lower()
            or (item.city and cleaned_q in item.city.lower())
            or (
                item.preferred_branch_code
                and cleaned_q in item.preferred_branch_code.lower()
            )
        ]
    cleaned_segment = segment.strip().upper() if segment else ""
    if cleaned_segment and cleaned_segment != "ALL":
        filtered = [item for item in filtered if item.segment == cleaned_segment]
    total = len(filtered)
    page_items = filtered[offset : offset + limit]
    return FixtureCustomerPageResponse(
        total=total,
        catalog_total=len(catalog),
        source_total=source_total,
        offset=offset,
        limit=limit,
        segments=segments,
        items=page_items,
    )


@router.get("/fixture-sample/{crm_customer_id}", response_model=FixtureCustomerItem)
def get_fixture_customer_detail(
    crm_customer_id: str,
    _: User = Depends(
        require_roles("admin", "analyst", "campaign_manager", "operator")
    ),
) -> FixtureCustomerItem:
    _ensure_fixture_customers_available()
    catalog = _load_fixture_customers_100()
    target = crm_customer_id.strip()
    for item in catalog:
        if item.crm_customer_id == target:
            return item
    raise HTTPException(
        status_code=404, detail="Customer not found in 100-customer fixture subset"
    )


@router.get("/seed", include_in_schema=False)
def reject_unsupported_seed_get() -> Response:
    # Static POST-only path must take priority over parameterized GET.
    return Response(status_code=405, headers={"Allow": "POST, OPTIONS"})


@router.get("/{customer_id}", response_model=CustomerResponse)
def get_customer(
    customer_id: DBId,
    db: Session = Depends(get_db),
    _: User = Depends(
        require_roles("admin", "analyst", "campaign_manager", "operator")
    ),
) -> Customer:
    customer = (
        db.query(Customer)
        .filter(Customer.id == customer_id, Customer.is_demo.is_(False))
        .first()
    )
    if not customer:
        raise HTTPException(status_code=404, detail="Customer not found")
    return customer


@router.post(
    "/seed",
    status_code=status.HTTP_410_GONE,
    deprecated=True,
)
def disable_demo_seed(_: User = Depends(require_roles("admin"))) -> None:
    raise HTTPException(
        status_code=status.HTTP_410_GONE,
        detail="Customer demo seeding has been permanently disabled.",
    )


@router.post("", response_model=CustomerResponse, status_code=status.HTTP_201_CREATED)
def create_customer(
    payload: CustomerCreate,
    request: Request,
    db: Session = Depends(get_db),
    actor: User = Depends(require_roles("admin")),
) -> Customer:
    if (
        db.query(Customer)
        .filter(Customer.customer_code == payload.customer_code)
        .first()
    ):
        raise HTTPException(status_code=409, detail="Customer code already exists")
    customer = Customer(**payload.model_dump(), source_type="registered")
    db.add(customer)
    db.flush()
    record_audit_event(
        db,
        request_id=request.state.request_id,
        correlation_id=request.state.correlation_id,
        event_type="customer.registered",
        actor_id=actor.id,
        entity_type="customer",
        entity_id=customer.id,
        details={
            "customer_code": customer.customer_code,
            "source_type": customer.source_type,
        },
    )
    db.commit()
    db.refresh(customer)
    return customer


@router.put("/{customer_id}/golden-identity")
def link_approved_golden_identity(
    customer_id: DBId,
    payload: GoldenIdentityLinkRequest,
    request: Request,
    db: Session = Depends(get_db),
    actor: User = Depends(require_roles("admin")),
) -> dict[str, int | str]:
    customer = db.get(Customer, customer_id)
    if customer is None or customer.is_demo:
        raise HTTPException(status_code=404, detail="Customer not found")
    golden = db.get(GoldenCustomer, payload.golden_customer_id)
    if golden is None or golden.status != "APPROVED":
        raise HTTPException(
            status_code=409, detail="Golden Customer identity is not approved"
        )
    exact_source_match = (
        db.query(SourceIdentityMapping)
        .filter(
            SourceIdentityMapping.source_customer_id == customer.customer_code,
            SourceIdentityMapping.golden_customer_id == golden.golden_customer_id,
        )
        .first()
    )
    approved_profile = (
        db.query(ProfileSnapshot.id)
        .filter(ProfileSnapshot.golden_customer_id == golden.golden_customer_id)
        .first()
    )
    if exact_source_match is None or approved_profile is None:
        raise HTTPException(
            status_code=409,
            detail="Customer code must match an approved Golden identity source exactly.",
        )
    other = (
        db.query(Customer)
        .filter(
            Customer.golden_customer_id == golden.golden_customer_id,
            Customer.id != customer.id,
            Customer.is_demo.is_(False),
        )
        .first()
    )
    if other is not None:
        raise HTTPException(status_code=409, detail="Golden identity is already linked")
    if customer.golden_customer_id not in (None, golden.golden_customer_id):
        raise HTTPException(
            status_code=409, detail="Customer already has a different Golden identity"
        )
    customer.golden_customer_id = golden.golden_customer_id
    record_audit_event(
        db,
        request_id=request.state.request_id,
        correlation_id=request.state.correlation_id,
        event_type="customer.golden_identity_linked",
        actor_id=actor.id,
        entity_type="customer",
        entity_id=customer.id,
        details={
            "golden_customer_id": golden.golden_customer_id,
            "identity_status": golden.status,
        },
    )
    db.commit()
    return {
        "customer_id": customer.id,
        "golden_customer_id": golden.golden_customer_id,
        "status": "linked",
    }


@router.get("/{customer_id}/provenance")
def customer_provenance(
    customer_id: DBId,
    limit: int = Query(default=100, ge=1, le=500),
    db: Session = Depends(get_db),
    _: User = Depends(
        require_roles("admin", "analyst", "campaign_manager", "operator")
    ),
) -> dict:
    customer = (
        db.query(Customer)
        .filter(Customer.id == customer_id, Customer.is_demo.is_(False))
        .first()
    )
    if customer is None:
        raise HTTPException(status_code=404, detail="Customer not found")
    features = (
        db.query(CustomerFeature)
        .filter(CustomerFeature.customer_id == customer_id)
        .order_by(CustomerFeature.computed_at.desc())
        .limit(limit)
        .all()
    )
    events = (
        db.query(AuditEvent)
        .filter(
            AuditEvent.entity_type == "customer",
            AuditEvent.entity_id == str(customer_id),
        )
        .order_by(AuditEvent.occurred_at.desc())
        .limit(limit)
        .all()
    )
    decisions = (
        db.query(DecisionTrace)
        .filter(DecisionTrace.customer_code == customer.customer_code)
        .order_by(DecisionTrace.created_at.desc())
        .limit(limit)
        .all()
    )
    return {
        "customer_id": customer_id,
        "source": "core.customers",
        "features": [
            {
                "feature": feature.feature_name,
                "value": feature.feature_value,
                "computed_at": feature.computed_at,
            }
            for feature in features
        ],
        "audit": [
            {
                "correlation_id": event.correlation_id,
                "event_type": event.event_type,
                "actor_id": event.actor_id,
                "details": event.details,
                "occurred_at": event.occurred_at,
            }
            for event in events
        ],
        "decision_traces": [
            {
                "correlation_id": decision.correlation_id,
                "trigger_event": decision.trigger_event,
                "decision_output": decision.decision_output,
                "steps": decision.step_logs,
                "created_at": decision.created_at,
            }
            for decision in decisions
        ],
    }
