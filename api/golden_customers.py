"""Read-only versioned Golden Customer serving API (not core demo customers)."""

from datetime import datetime, timezone
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Path, Query
from pydantic import BaseModel, ConfigDict, StringConstraints
from sqlalchemy import BigInteger, cast, func, literal, or_, select, union_all
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from api.customer_prediction import (
    MODEL_READ_ROLES,
    latest_prediction,
    restricted,
)
from api.database import get_db
from api.models import (
    AuditEvent,
    Customer,
    GoldenCustomer,
    ProfileSnapshot,
    ReviewAuditLog,
    RFMLifecycleSnapshot,
    SourceIdentityMapping,
    User,
)
from api.security import require_roles
from api.synthetic_feed import synthetic_feed_enabled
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
    # True bila deployment ini menyajikan data sintetis demo (gerbang demo aktif).
    is_simulated: bool = False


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


# Live identity status: a review decision updates identity.golden_customers, so the
# snapshot copy can be stale. LEFT JOIN + COALESCE keeps every profile visible and
# falls back to the snapshot status when no Golden row is readable (never drops
# rows; with the FK in place the result equals an INNER JOIN).
LIVE_IDENTITY_STATUS = func.coalesce(
    GoldenCustomer.status, ProfileSnapshot.identity_status
)
_GOLDEN_FOR_PROFILE = (
    GoldenCustomer.golden_customer_id == ProfileSnapshot.golden_customer_id
)


def _live_identity_status(db: Session, profile: ProfileSnapshot) -> str:
    """Status identitas terkini dari identity.golden_customers (bukan snapshot)."""
    status = db.scalar(
        select(GoldenCustomer.status).where(
            GoldenCustomer.golden_customer_id == profile.golden_customer_id
        )
    )
    return str(status) if status is not None else profile.identity_status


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
        _live_identity_status(db, profile),
    )


def _response(
    profile: ProfileSnapshot,
    segment: RFMLifecycleSnapshot | None,
    crm_customer: Customer | None,
    source_identity: tuple[str, str] | None,
    identity_status: str,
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
        identity_status=identity_status,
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
        is_simulated=synthetic_feed_enabled(),
    )


def _winners(source_batch_id: str | None, identity_status: str | None):
    """Rank one most recent snapshot per Golden ID *within* the filter scope.

    Window function produces exactly one most recent snapshot per Golden ID
    within the optional source_batch_id / identity_status filter scope.
    """
    base_filters = []
    if source_batch_id is not None:
        base_filters.append(ProfileSnapshot.source_batch_id == source_batch_id)
    if identity_status is not None:
        # Live status: the snapshot's copy can be stale after a review decision.
        base_filters.append(LIVE_IDENTITY_STATUS == identity_status)

    ranked_stmt = (
        select(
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
        .select_from(ProfileSnapshot)
        .outerjoin(GoldenCustomer, _GOLDEN_FOR_PROFILE)
    )
    if base_filters:
        ranked_stmt = ranked_stmt.where(*base_filters)
    ranked = ranked_stmt.subquery()
    return (
        select(ProfileSnapshot)
        .join(ranked, ranked.c.snapshot_id == ProfileSnapshot.id)
        .where(ranked.c.snapshot_rank == 1)
        .order_by(ProfileSnapshot.cutoff_at.desc(), ProfileSnapshot.golden_customer_id)
    )


SourceProjectionStatus = Literal["available", "unavailable"]


def _enrich(
    db: Session, profiles: list[ProfileSnapshot]
) -> tuple[list[GoldenCustomerResponse], SourceProjectionStatus]:
    """Batched enrichment of an already bounded selection of winners.

    Returns the rows plus the optional-source projection status.
    """
    source_projection_status: SourceProjectionStatus = "available"
    # Enrich the selected page in batches, not five roundtrips per profile.
    profile_ids = [p.id for p in profiles]
    segments: dict[int, RFMLifecycleSnapshot] = {}
    # Live identity status rides on the same bounded query (no extra roundtrip).
    live_by_profile: dict[int, str] = {}
    for profile_id, live_status, segment in db.execute(
        select(ProfileSnapshot.id, LIVE_IDENTITY_STATUS, RFMLifecycleSnapshot)
        .select_from(ProfileSnapshot)
        .outerjoin(GoldenCustomer, _GOLDEN_FOR_PROFILE)
        .outerjoin(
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
        live_by_profile.setdefault(profile_id, str(live_status))
        if segment is not None:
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
            source_projection_status = "unavailable"

    return [
        _response(
            p,
            segments.get(p.id),
            customers.get(p.golden_customer_id),
            source_identities.get(p.id),
            live_by_profile.get(p.id, p.identity_status),
        )
        for p in profiles
    ], source_projection_status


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
    profiles = list(
        db.scalars(_winners(source_batch_id, identity_status).limit(limit)).all()
    )
    if not profiles:
        return []
    return _enrich(db, profiles)[0]


class GoldenPageFilters(BaseModel):
    source_batch_id: str | None
    identity_status: str | None


class GoldenCustomerPage(BaseModel):
    items: list[GoldenCustomerResponse]
    total: int
    limit: int
    offset: int
    filters: GoldenPageFilters
    source_projection_status: Literal["available", "unavailable"]


@router.get("/page", response_model=GoldenCustomerPage)
def page_golden_customers(
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0, le=2_147_483_647),
    source_batch_id: str | None = Query(
        default=None, min_length=1, max_length=128, pattern=r"^[A-Za-z0-9._-]+$"
    ),
    identity_status: str | None = Query(
        default=None, pattern=r"^(PROVISIONAL|REVIEW_REQUIRED|APPROVED|REJECTED)$"
    ),
    db: Session = Depends(get_db),
    _: User = Depends(require_roles(*READ_ROLES)),
) -> GoldenCustomerPage:
    winners = _winners(source_batch_id, identity_status)
    # The scalar count survives an empty or out-of-range page. Both reads share
    # one statement snapshot; only bounded profile rows cross the DB boundary.
    scope = winners.order_by(None).cte("page_scope")
    page = (
        select(scope.c.id)
        .order_by(scope.c.cutoff_at.desc(), scope.c.golden_customer_id)
        .limit(limit)
        .offset(offset)
        .cte("page_ids")
    )
    totals = select(func.count().label("total")).select_from(scope).cte("page_total")
    rows = db.execute(
        select(ProfileSnapshot, totals.c.total)
        .select_from(totals)
        .outerjoin(page, literal(True))
        .outerjoin(ProfileSnapshot, ProfileSnapshot.id == page.c.id)
        .order_by(ProfileSnapshot.cutoff_at.desc(), ProfileSnapshot.golden_customer_id)
    ).all()
    total = rows[0].total
    profiles = [row[0] for row in rows if row[0] is not None]
    items, status = _enrich(db, profiles) if profiles else ([], "available")
    return GoldenCustomerPage(
        items=items,
        total=total,
        limit=limit,
        offset=offset,
        filters=GoldenPageFilters(
            source_batch_id=source_batch_id, identity_status=identity_status
        ),
        source_projection_status=status,
    )


class GoldenSummaryFilters(BaseModel):
    source_batch_id: str | None
    identity_status: str | None


class IdentityStatusCount(BaseModel):
    identity_status: str
    count: int


class LifecycleCount(BaseModel):
    lifecycle: str | None
    count: int


class RFMCount(BaseModel):
    rfm_code: str | None
    count: int


class GoldenCustomerSummary(BaseModel):
    filters: GoldenSummaryFilters
    source_projection_status: Literal["not_used"] = "not_used"
    total: int
    transaction_count: int
    retained_revenue: int
    visit_count: int
    renewal_count: int
    identity_status_counts: list[IdentityStatusCount]
    lifecycle_counts: list[LifecycleCount]
    rfm_counts: list[RFMCount]


@router.get("/summary", response_model=GoldenCustomerSummary)
def summarize_golden_customers(
    source_batch_id: str | None = Query(
        default=None, min_length=1, max_length=128, pattern=r"^[A-Za-z0-9._-]+$"
    ),
    identity_status: str | None = Query(
        default=None, pattern=r"^(PROVISIONAL|REVIEW_REQUIRED|APPROVED|REJECTED)$"
    ),
    db: Session = Depends(get_db),
    _: User = Depends(require_roles(*READ_ROLES)),
) -> GoldenCustomerSummary:
    # Filter before ranking, matching the legacy list's latest-within-scope rule.
    ranked_stmt = (
        select(
            ProfileSnapshot.id,
            ProfileSnapshot.golden_customer_id,
            ProfileSnapshot.cutoff_at,
            ProfileSnapshot.identity_registry_version,
            ProfileSnapshot.source_batch_id,
            LIVE_IDENTITY_STATUS.label("live_identity_status"),
            ProfileSnapshot.transaction_count,
            ProfileSnapshot.retained_revenue,
            ProfileSnapshot.visit_count,
            ProfileSnapshot.renewal_count,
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
        .select_from(ProfileSnapshot)
        .outerjoin(GoldenCustomer, _GOLDEN_FOR_PROFILE)
    )
    if source_batch_id is not None:
        ranked_stmt = ranked_stmt.where(
            ProfileSnapshot.source_batch_id == source_batch_id
        )
    if identity_status is not None:
        ranked_stmt = ranked_stmt.where(LIVE_IDENTITY_STATUS == identity_status)
    ranked = ranked_stmt.cte("summary_ranked_profiles")
    profiles = select(ranked).where(ranked.c.snapshot_rank == 1).cte("summary_profiles")

    # Deduplicate exact RFM matches before any SUM; neither rule nor status must match.
    rfm = RFMLifecycleSnapshot
    segments = (
        select(
            profiles.c.id.label("profile_id"),
            rfm.lifecycle,
            rfm.rfm_code,
            func.row_number()
            .over(
                partition_by=profiles.c.id,
                order_by=(rfm.generated_at.desc(), rfm.id.desc()),
            )
            .label("segment_rank"),
        )
        .join_from(
            profiles,
            rfm,
            (rfm.golden_customer_id == profiles.c.golden_customer_id)
            & (rfm.cutoff_at == profiles.c.cutoff_at)
            & (rfm.identity_registry_version == profiles.c.identity_registry_version)
            & (rfm.source_batch_id == profiles.c.source_batch_id),
        )
        .cte("summary_ranked_segments")
    )
    selected = (
        select(
            profiles.c.live_identity_status.label("identity_status"),
            profiles.c.transaction_count,
            profiles.c.retained_revenue,
            profiles.c.visit_count,
            profiles.c.renewal_count,
            segments.c.lifecycle,
            segments.c.rfm_code,
        )
        .select_from(
            profiles.outerjoin(
                segments,
                (segments.c.profile_id == profiles.c.id)
                & (segments.c.segment_rank == 1),
            )
        )
        .cte("summary_selected")
    )

    # A tagged UNION returns only aggregates and grouped buckets in one consistent
    # database statement, including on READ COMMITTED. Cast before SUM for wide math.
    metrics = ("transaction_count", "retained_revenue", "visit_count", "renewal_count")
    totals = select(
        literal("total").label("kind"),
        literal(None).label("key"),
        func.count().label("count"),
        *(
            func.coalesce(func.sum(cast(selected.c[name], BigInteger)), 0).label(name)
            for name in metrics
        ),
    ).select_from(selected)
    groups = []
    for name in ("identity_status", "lifecycle", "rfm_code"):
        groups.append(
            select(
                literal(name),
                selected.c[name],
                func.count(),
                *(literal(0) for _ in metrics),
            ).group_by(selected.c[name])
        )
    rows = db.execute(union_all(totals, *groups)).mappings().all()
    total = next(row for row in rows if row["kind"] == "total")
    buckets = {}
    for name in ("identity_status", "lifecycle", "rfm_code"):
        grouped = [row for row in rows if row["kind"] == name]
        grouped.sort(
            key=lambda row: (-row["count"], row["key"] is None, row["key"] or "")
        )
        buckets[name] = [{name: row["key"], "count": row["count"]} for row in grouped]
    return GoldenCustomerSummary(
        filters=GoldenSummaryFilters(
            source_batch_id=source_batch_id, identity_status=identity_status
        ),
        total=total["count"],
        transaction_count=total["transaction_count"],
        retained_revenue=total["retained_revenue"],
        visit_count=total["visit_count"],
        renewal_count=total["renewal_count"],
        identity_status_counts=[
            IdentityStatusCount(**bucket) for bucket in buckets["identity_status"]
        ],
        lifecycle_counts=[LifecycleCount(**bucket) for bucket in buckets["lifecycle"]],
        rfm_counts=[RFMCount(**bucket) for bucket in buckets["rfm_code"]],
    )


GOLDEN_ID_PATTERN = r"^[A-Za-z0-9-]+$"


def _can_read_models(user: User) -> bool:
    return bool({role.name for role in user.roles} & MODEL_READ_ROLES)


@router.get("/latest-predictions")
def golden_latest_predictions(
    golden_id: list[
        Annotated[
            str,
            StringConstraints(min_length=1, max_length=36, pattern=GOLDEN_ID_PATTERN),
        ]
    ] = Query(default=[], max_length=200),
    db: Session = Depends(get_db),
    user: User = Depends(require_roles(*READ_ROLES)),
) -> list[dict]:
    """Latest approved CHURN state for a page of Golden IDs (C360 table column)."""
    # Format is validated by the query schema, so bad IDs get the standard 422.
    ids = list(dict.fromkeys(golden_id))
    if not _can_read_models(user):
        return [restricted(value) for value in ids]
    now = datetime.now(timezone.utc)
    return [latest_prediction(db, value, now=now) for value in ids]


@router.get("/{golden_id}/latest-prediction")
def golden_latest_prediction(
    golden_id: str = Path(min_length=1, max_length=36, pattern=GOLDEN_ID_PATTERN),
    db: Session = Depends(get_db),
    user: User = Depends(require_roles(*READ_ROLES)),
) -> dict:
    """Churn/propensity/CLV for the profile; model data only for model-read roles."""
    if not _can_read_models(user):
        return restricted(golden_id)
    return latest_prediction(db, golden_id)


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
