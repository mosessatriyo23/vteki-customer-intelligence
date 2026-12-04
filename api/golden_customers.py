"""Read-only versioned Golden Customer serving API (not core demo customers)."""

from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Path, Query
from pydantic import BaseModel, ConfigDict
from sqlalchemy import func, or_, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from api.database import get_db
from api.models import (
    AuditEvent,
    Customer,
    ProfileSnapshot,
    ReviewAuditLog,
    RFMLifecycleSnapshot,
    SourceIdentityMapping,
    User,
)
from api.security import require_roles
from services.data.ingestion.source_tables import SOURCE_TABLES

router = APIRouter(prefix="/customers/golden", tags=["golden customer 360"])
READ_ROLES = ("admin", "analyst", "campaign_manager", "operator")


class GoldenCustomerResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    golden_customer_id: str
    cutoff_at: datetime
    generated_at: datetime
    identity_registry_version: str
    rule_version: str
    source_batch_id: str
    identity_status: str
    source_identity_count: int
    transaction_count: int
    retained_revenue: int
    visit_count: int
    renewal_count: int
    lifecycle: str | None = None
    rfm_code: str | None = None
    crm_customer_name: str | None = None
    crm_customer_code: str | None = None
    identity_mapping_status: str = "UNLINKED"


def _lookup_source_crm_identity(
    db: Session, profile: ProfileSnapshot
) -> tuple[str, str] | None:
    """Read-only minimal name projection from source.crm_customers via exact
    persisted identity.source_identity_mapping (no phone/email PII projected).
    """
    source_crm = SOURCE_TABLES["crm_customers"]
    try:
        with db.begin_nested():
            row = db.execute(
                select(source_crm.c.crm_customer_id, source_crm.c.full_name)
                .join(
                    SourceIdentityMapping,
                    SourceIdentityMapping.source_customer_id
                    == source_crm.c.crm_customer_id,
                )
                .where(
                    SourceIdentityMapping.golden_customer_id
                    == profile.golden_customer_id,
                    SourceIdentityMapping.source_batch_id == profile.source_batch_id,
                    SourceIdentityMapping.registry_version
                    == profile.identity_registry_version,
                    source_crm.c.source_batch_id == profile.source_batch_id,
                )
                .order_by(SourceIdentityMapping.source_customer_id.asc())
                .limit(1)
            ).first()
    except SQLAlchemyError:
        return None
    if row is None:
        return None
    return (str(row[0]), str(row[1]))


def _serialize(db: Session, profile: ProfileSnapshot) -> GoldenCustomerResponse:
    # RFM may use a different rule_version: join by Golden, cutoff, registry,
    # and batch. Never associate an unrelated model version or source batch.
    segment = db.scalars(
        select(RFMLifecycleSnapshot)
        .where(
            RFMLifecycleSnapshot.golden_customer_id == profile.golden_customer_id,
            RFMLifecycleSnapshot.cutoff_at == profile.cutoff_at,
            RFMLifecycleSnapshot.identity_registry_version
            == profile.identity_registry_version,
            RFMLifecycleSnapshot.source_batch_id == profile.source_batch_id,
        )
        .order_by(
            RFMLifecycleSnapshot.generated_at.desc(),
            RFMLifecycleSnapshot.id.desc(),
        )
        .limit(1)
    ).first()
    # Strictly join CRM customer by exact golden_customer_id only.
    # Never match by row order, index, or name similarity.
    crm_customer = db.scalars(
        select(Customer)
        .where(Customer.golden_customer_id == profile.golden_customer_id)
        .order_by(Customer.id.asc())
        .limit(1)
    ).first()
    return _response(
        profile,
        segment,
        crm_customer,
        _lookup_source_crm_identity(db, profile) if crm_customer is None else None,
    )


def _response(
    profile: ProfileSnapshot,
    segment: RFMLifecycleSnapshot | None,
    crm_customer: Customer | None,
    source_identity: tuple[str, str] | None,
) -> GoldenCustomerResponse:
    crm_customer_name: str | None = None
    crm_customer_code: str | None = None
    identity_mapping_status = "UNLINKED"
    if crm_customer is not None:
        crm_customer_name = crm_customer.full_name
        crm_customer_code = crm_customer.customer_code
        identity_mapping_status = "MAPPED_CRM"
    elif source_identity is not None:
        crm_customer_code, crm_customer_name = source_identity
        identity_mapping_status = "MAPPED_SOURCE"
    return GoldenCustomerResponse(
        golden_customer_id=profile.golden_customer_id,
        cutoff_at=profile.cutoff_at,
        generated_at=profile.generated_at,
        identity_registry_version=profile.identity_registry_version,
        rule_version=profile.rule_version,
        source_batch_id=profile.source_batch_id,
        identity_status=profile.identity_status,
        source_identity_count=profile.source_identity_count,
        transaction_count=profile.transaction_count,
        retained_revenue=profile.retained_revenue,
        visit_count=profile.visit_count,
        renewal_count=profile.renewal_count,
        lifecycle=segment.lifecycle if segment else None,
        rfm_code=segment.rfm_code if segment else None,
        crm_customer_name=crm_customer_name,
        crm_customer_code=crm_customer_code,
        identity_mapping_status=identity_mapping_status,
    )


@router.get("", response_model=list[GoldenCustomerResponse])
def list_golden_customers(
    limit: int = Query(default=50, ge=1, le=200),
    source_batch_id: str | None = Query(
        default=None,
        min_length=1,
        max_length=128,
        pattern=r"^[A-Za-z0-9._-]+$",
    ),
    identity_status: str | None = Query(
        default=None, pattern=r"^(PROVISIONAL|APPROVED|REJECTED)$"
    ),
    db: Session = Depends(get_db),
    _: User = Depends(require_roles(*READ_ROLES)),
) -> list[GoldenCustomerResponse]:
    # Window function produces exactly one most recent snapshot per Golden ID
    # within the optional source_batch_id / identity_status filter scope.
    base_filters = []
    if source_batch_id is not None:
        base_filters.append(ProfileSnapshot.source_batch_id == source_batch_id)
    if identity_status is not None:
        base_filters.append(ProfileSnapshot.identity_status == identity_status)

    ranked_stmt = select(
        ProfileSnapshot.id.label("snapshot_id"),
        func.row_number()
        .over(
            partition_by=ProfileSnapshot.golden_customer_id,
            order_by=(
                ProfileSnapshot.cutoff_at.desc(),
                ProfileSnapshot.generated_at.desc(),
                ProfileSnapshot.id.desc(),
            ),
        )
        .label("snapshot_rank"),
    )
    if base_filters:
        ranked_stmt = ranked_stmt.where(*base_filters)
    ranked = ranked_stmt.subquery()
    profiles = db.scalars(
        select(ProfileSnapshot)
        .join(ranked, ranked.c.snapshot_id == ProfileSnapshot.id)
        .where(ranked.c.snapshot_rank == 1)
        .order_by(ProfileSnapshot.cutoff_at.desc(), ProfileSnapshot.golden_customer_id)
        .limit(limit)
    ).all()
    if not profiles:
        return []

    # Enrich the selected page in batches, not five roundtrips per profile.
    profile_ids = [p.id for p in profiles]
    segments: dict[int, RFMLifecycleSnapshot] = {}
    for profile_id, segment in db.execute(
        select(ProfileSnapshot.id, RFMLifecycleSnapshot)
        .join(
            RFMLifecycleSnapshot,
            (
                RFMLifecycleSnapshot.golden_customer_id
                == ProfileSnapshot.golden_customer_id
            )
            & (RFMLifecycleSnapshot.cutoff_at == ProfileSnapshot.cutoff_at)
            & (
                RFMLifecycleSnapshot.identity_registry_version
                == ProfileSnapshot.identity_registry_version
            )
            & (RFMLifecycleSnapshot.source_batch_id == ProfileSnapshot.source_batch_id),
        )
        .where(ProfileSnapshot.id.in_(profile_ids))
        .order_by(
            RFMLifecycleSnapshot.generated_at.desc(), RFMLifecycleSnapshot.id.desc()
        )
    ):
        segments.setdefault(profile_id, segment)

    customers: dict[str, Customer] = {}
    for customer in db.scalars(
        select(Customer)
        .where(
            Customer.golden_customer_id.in_([p.golden_customer_id for p in profiles])
        )
        .order_by(Customer.id.asc())
    ):
        if customer.golden_customer_id is not None:
            customers.setdefault(customer.golden_customer_id, customer)

    source_identities: dict[int, tuple[str, str]] = {}
    unmatched = [p.id for p in profiles if p.golden_customer_id not in customers]
    if unmatched:
        source_crm = SOURCE_TABLES["crm_customers"]
        try:
            with db.begin_nested():
                source_rows = db.execute(
                    select(
                        ProfileSnapshot.id,
                        source_crm.c.crm_customer_id,
                        source_crm.c.full_name,
                    )
                    .join(
                        SourceIdentityMapping,
                        (
                            SourceIdentityMapping.golden_customer_id
                            == ProfileSnapshot.golden_customer_id
                        )
                        & (
                            SourceIdentityMapping.source_batch_id
                            == ProfileSnapshot.source_batch_id
                        )
                        & (
                            SourceIdentityMapping.registry_version
                            == ProfileSnapshot.identity_registry_version
                        ),
                    )
                    .join(
                        source_crm,
                        (
                            source_crm.c.crm_customer_id
                            == SourceIdentityMapping.source_customer_id
                        )
                        & (
                            source_crm.c.source_batch_id
                            == ProfileSnapshot.source_batch_id
                        ),
                    )
                    .where(ProfileSnapshot.id.in_(unmatched))
                    .order_by(SourceIdentityMapping.source_customer_id.asc())
                ).all()
            for row in source_rows:
                source_identities.setdefault(row[0], (str(row[1]), str(row[2])))
        except SQLAlchemyError:
            # Optional source schema/permissions must not abort the read session.
            pass

    return [
        _response(
            p,
            segments.get(p.id),
            customers.get(p.golden_customer_id),
            source_identities.get(p.id),
        )
        for p in profiles
    ]


@router.get("/{golden_id}", response_model=GoldenCustomerResponse)
def get_golden_customer(
    golden_id: str = Path(min_length=1, max_length=36, pattern=r"^[A-Za-z0-9-]+$"),
    db: Session = Depends(get_db),
    _: User = Depends(require_roles(*READ_ROLES)),
) -> GoldenCustomerResponse:
    profile = db.scalars(
        select(ProfileSnapshot)
        .where(ProfileSnapshot.golden_customer_id == golden_id)
        .order_by(
            ProfileSnapshot.cutoff_at.desc(),
            ProfileSnapshot.generated_at.desc(),
            ProfileSnapshot.id.desc(),
        )
        .limit(1)
    ).first()
    if profile is None:
        raise HTTPException(
            status_code=404, detail="Golden customer snapshot not found"
        )
    return _serialize(db, profile)


@router.get("/{golden_id}/provenance")
def golden_customer_provenance(
    golden_id: str = Path(min_length=1, max_length=36, pattern=r"^[A-Za-z0-9-]+$"),
    limit: int = Query(default=100, ge=1, le=200),
    db: Session = Depends(get_db),
    _: User = Depends(require_roles("admin", "analyst")),
) -> dict:
    profile = get_golden_customer(golden_id=golden_id, db=db, _=_)
    mappings = db.scalars(
        select(SourceIdentityMapping)
        .where(SourceIdentityMapping.golden_customer_id == golden_id)
        .order_by(SourceIdentityMapping.source_customer_id)
        .limit(limit)
    ).all()
    reviews = db.scalars(
        select(ReviewAuditLog)
        .where(
            or_(
                ReviewAuditLog.previous_golden_id == golden_id,
                ReviewAuditLog.new_golden_id == golden_id,
            )
        )
        .order_by(ReviewAuditLog.performed_at.desc())
        .limit(limit)
    ).all()
    events = db.scalars(
        select(AuditEvent)
        .where(
            AuditEvent.entity_type == "golden_customer",
            AuditEvent.entity_id == golden_id,
        )
        .order_by(AuditEvent.occurred_at.desc())
        .limit(limit)
    ).all()
    return {
        "golden_customer_id": golden_id,
        "source": "customer360.profile_snapshots",
        "snapshot": profile,
        "mapping": [
            {
                "source_customer_id": m.source_customer_id,
                "source_batch_id": m.source_batch_id,
                "registry_version": m.registry_version,
                "assignment_type": m.assignment_type,
                "assigned_at": m.assigned_at,
            }
            for m in mappings
        ],
        "review_audit": [
            {
                "action": r.action,
                "actor_id": r.actor_id,
                "correlation_id": r.correlation_id,
                "performed_at": r.performed_at,
            }
            for r in reviews
        ],
        "audit": [
            {
                "event_type": e.event_type,
                "correlation_id": e.correlation_id,
                "occurred_at": e.occurred_at,
            }
            for e in events
        ],
    }
