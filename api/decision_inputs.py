"""Database adapters for the pure NBA decision services."""

from datetime import datetime, timezone
from typing import Any, Iterable, Mapping

from sqlalchemy import and_, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from api.models import (
    CampaignContactHistory,
    Customer,
    GoldenCustomer,
    ModelPredictionRecord,
    ModelPredictionRun,
    SourceIdentityMapping,
)
from api.synthetic_feed import SIMULATED_LABEL, synthetic_feed_enabled
from services.data.ingestion.source_tables import SOURCE_TABLES
from services.data.models.prediction_review import CONTRACT_STATUSES
from services.data.safety_adapters import consent_to_k10, service_cases_to_tickets
from services.decision.nba.engine import EligibilityProfile, ProductSuitability
from services.decision.policy.fatigue import ContactRecord
from services.decision.policy.suppression import ComplaintStatus

CHURN_PREDICTION_TYPE = "CHURN"

CR_DEMO_01 = "CR-DEMO-01"
"""Otorisasi demo (docs/christ_business/reference/CR_DEMO_01_K04_SERVING.md).

Hanya berlaku bila gerbang demo sintetis aktif, run berlabel sintetis, dan run sudah
`usage_approved = True`. Tidak pernah berlaku di produksi.
"""

# Hanya SCHEMA_PARTIAL yang bisa dimaafkan CR-DEMO-01. INVALID_SCORE (nilai di luar
# rentang/NaN) tetap ditolak walau sintetis.
CR_DEMO_EXEMPTABLE_STATUSES = frozenset({"SCHEMA_PARTIAL"})

# Exact source columns the NBA/nudge loaders read. scripts/runtime_roles.sql grants
# vteki_api SELECT on these columns only (no phone, email, raw payload);
# tests/security/test_source_column_grants.py keeps both lists in sync.
# crm_customers.full_name is the existing Golden 360 name projection grant; the
# fact package uses only its first token.
SOURCE_COLUMNS_READ: dict[str, tuple[str, ...]] = {
    "consent_events": (
        "source_consent_id",
        "source_customer_ref",
        "purpose",
        "channel_code",
        "state",
        "captured_at",
        "expires_at",
    ),
    "service_cases": (
        "source_case_id",
        "source_customer_ref",
        "category",
        "severity",
        "status",
        "opened_at",
        "closed_at",
    ),
    "crm_customers": (
        "crm_customer_id",
        "full_name",
        "join_date",
        "preferred_branch_code",
    ),
    "membership_events": ("source_customer_ref", "expires_at"),
    "transactions": ("source_transaction_id", "source_customer_ref"),
    "transaction_items": ("source_transaction_id", "item_code"),
    "catalogue_items": (
        "item_code",
        "item_type",
        "category",
        "availability_flag",
        "status",
    ),
    "branches": ("branch_code", "branch_name"),
}


def _columns(table: Any, table_name: str) -> list[Any]:
    return [table.c[name] for name in SOURCE_COLUMNS_READ[table_name]]


def load_approved_customer_golden_refs(
    db: Session, customers: Iterable[Customer]
) -> dict[int, str]:
    """Return only exact, currently approved app-customer to Golden ID mappings.

    Customer.customer_code is used solely to verify the exact source identity
    mapping; it is never returned as a score lookup key.
    """
    customer_rows = list(customers)
    if not customer_rows:
        return {}

    customer_ids = [customer.id for customer in customer_rows]
    rows = (
        db.query(Customer.id, Customer.golden_customer_id)
        .join(
            GoldenCustomer,
            GoldenCustomer.golden_customer_id == Customer.golden_customer_id,
        )
        .join(
            SourceIdentityMapping,
            and_(
                SourceIdentityMapping.source_customer_id == Customer.customer_code,
                SourceIdentityMapping.golden_customer_id == Customer.golden_customer_id,
            ),
        )
        .filter(
            Customer.id.in_(customer_ids),
            Customer.is_demo.is_(False),
            GoldenCustomer.status == "APPROVED",
        )
        .all()
    )
    return {int(customer_id): str(golden_id) for customer_id, golden_id in rows}


def _aware_instant(value: object) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.utcoffset() is not None else None


def _is_simulated_row(record: ModelPredictionRecord, run: ModelPredictionRun) -> bool:
    """Label sintetis harus ada di manifest run DAN di baris (dua sisi, bukan tebakan)."""
    manifest = run.manifest if isinstance(run.manifest, dict) else {}
    source = record.source_record if isinstance(record.source_record, dict) else {}
    return manifest.get("is_simulated") is True and source.get("is_simulated") is True


def load_serving_score_row(
    db: Session, customer_ref: str, env: Mapping[str, str] | None = None
) -> dict[str, Any] | None:
    """Return the latest stored prediction row for the exact customer identity.

    The service applies the independent-review and completeness gates. Missing
    score fields remain ``None`` so an incomplete Moses contract fails closed.

    CR-DEMO-01: a synthetic run that is approved for use is served as
    CONTRACT_COMPLIANT only while the synthetic demo gate is open. Outside that
    gate the producer status is returned unchanged and fails closed.
    """
    # cutoff_at is stored as text, so SQL cannot order it chronologically. Load
    # only this customer's CHURN history (small, indexed by customer_id) and
    # order by the parsed instant here.
    candidates = (
        db.query(ModelPredictionRecord, ModelPredictionRun)
        .join(ModelPredictionRun, ModelPredictionRun.id == ModelPredictionRecord.run_id)
        .filter(
            ModelPredictionRecord.customer_id == customer_ref,
            ModelPredictionRun.prediction_type == CHURN_PREDICTION_TYPE,
        )
        .all()
    )
    keyed: list[tuple[tuple[datetime, datetime, int], Any, Any]] = []
    for record, run in candidates:
        cutoff = _aware_instant(record.cutoff_at)
        if cutoff is None:
            # An unorderable row could be the newest one; never score around it.
            return None
        imported = run.imported_at
        if imported.tzinfo is None:
            imported = imported.replace(tzinfo=timezone.utc)
        keyed.append(((cutoff, imported, record.id), record, run))
    if not keyed:
        return None

    _, record, run = max(keyed, key=lambda item: item[0])
    # The newest record decides; an older clean run must not hide it. A
    # non-serving newest row is returned WITH its contract_status so the pure
    # service rejects it as "present, not approved" instead of "missing".
    source = record.source_record if isinstance(record.source_record, dict) else {}
    raw_reasons = record.reason_codes if isinstance(record.reason_codes, list) else []
    reason_codes = [
        item.get("code") if isinstance(item, dict) else item for item in raw_reasons
    ]
    contract_status = (
        record.contract_status
        if record.contract_status in CONTRACT_STATUSES
        # Rows stored before the importer enforced a status ("unknown") must not
        # become serving-ready once their run is approved.
        else "SCHEMA_PARTIAL"
    )
    simulated = _is_simulated_row(record, run)
    exemption: str | None = None
    if (
        simulated
        and contract_status in CR_DEMO_EXEMPTABLE_STATUSES
        and run.usage_approved is True
        and synthetic_feed_enabled(env)
    ):
        contract_status = "CONTRACT_COMPLIANT"
        exemption = CR_DEMO_01
    return {
        "customer_id": record.customer_id,
        "churn_score": record.score,
        "churn_risk_band": record.band,
        "propensity_purchase": source.get("propensity_purchase"),
        "propensity_renew": source.get("propensity_renew"),
        "clv_amount": source.get("clv_amount"),
        "clv_tier": source.get("clv_tier"),
        "lifecycle_stage": source.get("lifecycle_stage"),
        # Christ's contract derives score age from the prediction cutoff, never
        # from import time (which could incorrectly renew an old score).
        "score_generated_at": record.cutoff_at,
        "reason_codes": reason_codes,
        "contract_status": contract_status,
        "contract_exemption": exemption,
        "is_simulated": simulated,
        "model_version": run.model_version,
        "review_status": run.review_status,
        "reviewed_by": run.reviewed_by,
        "submitted_by": run.submitted_by,
        # Explicit admin decision, separate from review. Imports default to NULL;
        # author identity comes from the trusted decision, never the manifest.
        "usage_approved": run.usage_approved,
        "usage_decided_by": run.usage_decided_by,
        "usage_decided_at": run.usage_decided_at,
        "model_author": run.model_author,
        "score_explanation": source.get("score_explanation"),
    }


def load_contact_history(
    db: Session, *, customer_db_id: int, customer_ref: str
) -> list[ContactRecord]:
    """Load persisted campaign contacts for the exact application customer."""
    rows = (
        db.query(CampaignContactHistory)
        .filter(CampaignContactHistory.customer_id == customer_db_id)
        .order_by(CampaignContactHistory.sent_at.asc(), CampaignContactHistory.id.asc())
        .all()
    )
    return [
        ContactRecord(
            customer_id=customer_ref,
            action_id=row.action_id,
            channel=row.channel,
            sent_at=row.sent_at,
            is_commercial=row.is_commercial,
        )
        for row in rows
    ]


# Demo-only global consent assumption (CR Christ, Iterasi 1). Used ONLY when the
# synthetic feed gate is open; channel rows still decide each channel.
DEMO_GLOBAL_CONSENT_STATUS = "OPT_IN"


def _json_safe_row(row: Mapping[str, Any]) -> dict[str, Any]:
    """Adapter K-10 parses ISO-8601 strings with an offset; SQLite returns naive datetimes."""
    safe: dict[str, Any] = {}
    for key, value in row.items():
        if isinstance(value, datetime):
            aware = (
                value
                if value.tzinfo is not None
                else value.replace(tzinfo=timezone.utc)
            )
            safe[key] = aware.isoformat()
        else:
            safe[key] = value
    return safe


def load_customer_consent_doc(
    db: Session,
    *,
    golden_ref: str,
    cutoff: datetime | None = None,
    env: Mapping[str, str] | None = None,
) -> dict[str, Any] | None:
    """Return a K-10 consent document from the synthetic demo feed, or None.

    None (fail-closed) when: the gate is closed, no exact approved source mapping
    exists, the feed has no rows for the customer, or the rows fail adapter checks.
    """
    if not synthetic_feed_enabled(env):
        return None
    effective_cutoff = cutoff or datetime.now(timezone.utc)
    source_ids = sorted(
        {
            str(source_id)
            for source_id in db.execute(
                select(SourceIdentityMapping.source_customer_id).where(
                    SourceIdentityMapping.golden_customer_id == golden_ref
                )
            ).scalars()
        }
    )
    if not source_ids:
        return None
    consent = SOURCE_TABLES["consent_events"]
    rows = [
        _json_safe_row(dict(row))
        for row in db.execute(
            select(*_columns(consent, "consent_events")).where(
                consent.c.source_customer_ref.in_(source_ids)
            )
        ).mappings()
    ]
    if not rows:
        return None
    try:
        doc = consent_to_k10(
            rows,
            customer_id=golden_ref,
            verified_source_to_golden={
                source_id: golden_ref for source_id in source_ids
            },
            cutoff=effective_cutoff,
            global_status=DEMO_GLOBAL_CONSENT_STATUS,
            purpose="MARKETING",
        )
    except ValueError:
        return None
    if doc is None:
        return None
    doc["is_simulated"] = True
    doc["simulated_label"] = SIMULATED_LABEL
    return doc


# ---------------------------------------------------------------------------
# Loader komplain, eligibility, dan suitability (Iterasi 2, CR Christ).
# Setiap loader mengembalikan None bila sumber belum tersambung (fail-closed).
# ---------------------------------------------------------------------------

# Pemetaan (severity sumber, status sumber) -> (status kebijakan, severity kebijakan).
# Sesuai CR: SEVERE terbuka/sedang ditangani -> OPEN_SEVERE; severity lain yang
# terbuka/sedang ditangani -> tiket komplain aktif (OPEN_MILD) untuk RM_CONTACT dan
# faktor konteks UNRESOLVED_COMPLAINT; RESOLVED tidak aktif.
SERVICE_CASE_CLASSIFICATION: dict[tuple[str, str], tuple[ComplaintStatus, str]] = {}
for _severity in ("LOW", "MEDIUM", "HIGH", "SEVERE"):
    for _status in ("OPEN", "IN_PROGRESS"):
        SERVICE_CASE_CLASSIFICATION[(_severity, _status)] = (
            (ComplaintStatus.OPEN_SEVERE, "SEVERE")
            if _severity == "SEVERE"
            else (ComplaintStatus.OPEN_MILD, "MILD")
        )
    SERVICE_CASE_CLASSIFICATION[(_severity, "RESOLVED")] = (
        ComplaintStatus.RESOLVED,
        "LOW",
    )


def _mapped_source_ids(db: Session, golden_ref: str) -> list[str]:
    return sorted(
        {
            str(source_id)
            for source_id in db.execute(
                select(SourceIdentityMapping.source_customer_id).where(
                    SourceIdentityMapping.golden_customer_id == golden_ref
                )
            ).scalars()
        }
    )


def _read_source_table(
    db: Session, table_name: str, source_ids: list[str], ref_column: str
) -> list[dict[str, Any]] | None:
    """Rows of a source table for the mapped source IDs; None if not connected.

    Only the columns in SOURCE_COLUMNS_READ are selected (least privilege).
    """
    table = SOURCE_TABLES[table_name]
    try:
        with db.begin_nested():
            rows = (
                db.execute(
                    select(*_columns(table, table_name)).where(
                        getattr(table.c, ref_column).in_(source_ids)
                    )
                )
                .mappings()
                .all()
            )
    except SQLAlchemyError:
        return None
    return [dict(row) for row in rows]


def _aware(value: Any) -> datetime | None:
    if isinstance(value, datetime):
        return value if value.tzinfo is not None else value.replace(tzinfo=timezone.utc)
    if isinstance(value, str):
        return _aware_instant(value)
    return None


def load_complaint_tickets(
    db: Session, *, golden_ref: str, cutoff: datetime | None = None
) -> list | None:
    """ComplaintTicket list for one Golden customer; None if source not connected."""
    source_ids = _mapped_source_ids(db, golden_ref)
    if not source_ids:
        return None
    rows = _read_source_table(db, "service_cases", source_ids, "source_customer_ref")
    if rows is None:
        return None
    when = cutoff or datetime.now(timezone.utc)
    try:
        tickets = service_cases_to_tickets(
            [_json_safe_row(row) for row in rows],
            customer_id=golden_ref,
            verified_source_to_golden={
                source_id: golden_ref for source_id in source_ids
            },
            cutoff=when,
            classification=SERVICE_CASE_CLASSIFICATION,
        )
    except ValueError:
        return None
    return tickets


def _purchase_categories(db: Session, source_ids: list[str]) -> set[str] | None:
    """Kategori katalog yang pernah dibeli pelanggan (riwayat transaksi); None bila tak terbaca."""
    transactions = SOURCE_TABLES["transactions"]
    items = SOURCE_TABLES["transaction_items"]
    catalogue = SOURCE_TABLES["catalogue_items"]
    try:
        with db.begin_nested():
            item_codes: set[str] = set(
                db.execute(
                    select(items.c.item_code)
                    .join(
                        transactions,
                        transactions.c.source_transaction_id
                        == items.c.source_transaction_id,
                    )
                    .where(transactions.c.source_customer_ref.in_(source_ids))
                ).scalars()
            )
            if not item_codes:
                return set()
            categories: set[str] = set(
                db.execute(
                    select(catalogue.c.category).where(
                        catalogue.c.item_code.in_(item_codes)
                    )
                ).scalars()
            )
    except SQLAlchemyError:
        return None
    return {str(category) for category in categories}


def load_eligibility_profile(
    db: Session, *, golden_ref: str, cutoff: datetime | None = None
) -> EligibilityProfile | None:
    """Tenure, membership, and purchase categories; None if unavailable.

    days_until_replenishment stays None: no approved replenishment-cycle source is
    wired, so SERVICE_REMINDER remains not eligible (fail-closed).
    """
    source_ids = _mapped_source_ids(db, golden_ref)
    if not source_ids:
        return None
    crm_rows = _read_source_table(db, "crm_customers", source_ids, "crm_customer_id")
    if not crm_rows:
        return None
    when = cutoff or datetime.now(timezone.utc)
    join_value = crm_rows[0]["join_date"]
    join_day = join_value.date() if isinstance(join_value, datetime) else join_value
    if join_day is None:
        return None
    tenure_days = (when.date() - join_day).days
    if tenure_days < 0:
        return None

    event_rows = _read_source_table(
        db, "membership_events", source_ids, "source_customer_ref"
    )
    if event_rows is None:
        return None
    latest_expiry: datetime | None = None
    for row in event_rows:
        expiry = _aware(row["expires_at"])
        if expiry is not None and (latest_expiry is None or expiry > latest_expiry):
            latest_expiry = expiry
    active = latest_expiry is not None and latest_expiry > when
    remaining = max(0, (latest_expiry - when).days) if active and latest_expiry else 0

    purchased = _purchase_categories(db, source_ids)
    if purchased is None:
        return None

    win_back = (
        db.query(CampaignContactHistory.id)
        .filter(
            CampaignContactHistory.customer_ref == golden_ref,
            CampaignContactHistory.action_id == "WIN_BACK_OFFER",
        )
        .first()
        is not None
    )
    return EligibilityProfile(
        customer_id=golden_ref,
        tenure_days=tenure_days,
        membership_days_remaining=remaining,
        has_active_membership=active,
        purchased_categories=sorted(purchased),
        has_active_win_back_offer=win_back,
        days_until_replenishment=None,
    )


# ---------------------------------------------------------------------------
# Product suitability (FRD §10.1 & TRD §6.1). Aturan pemetaan kategori.
# ---------------------------------------------------------------------------

PRODUCT_BOUND_ACTIONS: frozenset[str] = frozenset(
    {"RETENTION_OUTREACH", "SERVICE_REMINDER", "CROSS_SELL", "UPSELL"}
)
"""Aksi yang membutuhkan item katalog tertentu agar bisa ditawarkan."""

CATALOGUE_FREE_ACTIONS: tuple[str, ...] = (
    "COMPLAINT_RESOLUTION",
    "RELATIONSHIP_MANAGER_CONTACT",
    "RENEWAL_REMINDER",
    "EDUCATION",
    "LOYALTY_REWARD",
    "WIN_BACK_OFFER",
)
"""Aksi yang tidak merujuk item katalog; selalu lolos gerbang suitability produk."""

ADJACENT_CATEGORIES: dict[str, frozenset[str]] = {
    # PROVISIONAL: peta kategori bersebelahan belum disetujui (menunggu Christ).
    "HAIR_CARE": frozenset({"PERSONAL_CARE", "ACCESSORIES"}),
    "PERSONAL_CARE": frozenset({"HAIR_CARE", "NAIL_CARE"}),
    "NAIL_CARE": frozenset({"PERSONAL_CARE"}),
    "ACCESSORIES": frozenset({"HAIR_CARE"}),
}


def _suitability_from_catalogue(
    items: list[dict[str, Any]], history_categories: set[str]
) -> ProductSuitability:
    """Terjemahkan katalog ACTIVE + riwayat kategori menjadi daftar aksi tersedia.

    Gerbang produk di engine memperlakukan daftar `available` kosong sebagai
    "tanpa batasan". Karena itu aksi yang tidak terpenuhi dimasukkan ke
    `unsuitable` secara eksplisit, dan aksi tanpa rujukan katalog selalu tersedia,
    sehingga daftar available tidak pernah kosong (fail-closed).
    """
    available_items = [item for item in items if item["availability_flag"] is True]
    categories_available = {item["category"] for item in available_items}
    adjacent_pool: set[str] = set()
    for category in history_categories:
        adjacent_pool |= ADJACENT_CATEGORIES.get(category, frozenset())

    satisfied: set[str] = set()
    if categories_available & history_categories:
        satisfied.add("RETENTION_OUTREACH")
    if any(
        item["item_type"] == "PRODUCT" and item["category"] in history_categories
        for item in available_items
    ):
        satisfied.add("SERVICE_REMINDER")
    if any(
        item["category"] in adjacent_pool and item["category"] not in history_categories
        for item in available_items
    ):
        satisfied.add("CROSS_SELL")
    if any(item["item_type"] == "SERVICE" for item in available_items):
        satisfied.add("UPSELL")

    unsuitable = sorted(PRODUCT_BOUND_ACTIONS - satisfied)
    available = sorted(satisfied | set(CATALOGUE_FREE_ACTIONS))
    return ProductSuitability(
        available_action_ids=available,
        unsuitable_action_ids=unsuitable,
        is_simulated=False,
    )


def _demo_product_suitability() -> ProductSuitability:
    """Sampel demo: semua aksi bisnis tersedia, ditandai sintetis (bukan data nyata)."""
    return ProductSuitability(
        available_action_ids=sorted(
            PRODUCT_BOUND_ACTIONS | set(CATALOGUE_FREE_ACTIONS)
        ),
        unsuitable_action_ids=[],
        is_simulated=True,
    )


def load_product_suitability(
    db: Session,
    *,
    golden_ref: str,
    env: Mapping[str, str] | None = None,
) -> ProductSuitability | None:
    """ProductSuitability untuk satu Golden customer; None bila belum tersambung.

    - Tanpa pemetaan identitas yang pasti -> None (fail-closed).
    - Katalog berisi data -> dihitung dari availability_flag, status ACTIVE, dan
      riwayat kategori pelanggan.
    - Katalog kosong dan gerbang demo sintetis aktif -> sampel ber-flag
      is_simulated=True. Di luar gerbang demo -> None.
    """
    source_ids = _mapped_source_ids(db, golden_ref)
    if not source_ids:
        return None

    catalogue = SOURCE_TABLES["catalogue_items"]
    try:
        with db.begin_nested():
            total_rows = db.execute(select(catalogue.c.item_code).limit(1)).first()
            rows = (
                db.execute(
                    select(
                        catalogue.c.item_code,
                        catalogue.c.item_type,
                        catalogue.c.category,
                        catalogue.c.availability_flag,
                    ).where(catalogue.c.status == "ACTIVE")
                )
                .mappings()
                .all()
            )
    except SQLAlchemyError:
        return None

    if total_rows is None:
        if synthetic_feed_enabled(env):
            return _demo_product_suitability()
        return None

    history = _purchase_categories(db, source_ids)
    if history is None:
        return None
    items = [
        {
            "item_code": str(row["item_code"]),
            "item_type": str(row["item_type"]),
            "category": str(row["category"]),
            "availability_flag": bool(row["availability_flag"]),
        }
        for row in rows
    ]
    return _suitability_from_catalogue(items, history)


# ---------------------------------------------------------------------------
# Fact package kampanye (variabel whitelist template nudge). Hanya nilai dari
# sumber nyata atau dari konfigurasi kampanye K-08; tidak ada teks karangan.
# ---------------------------------------------------------------------------


def load_campaign_fact_package(
    db: Session, *, golden_ref: str, offer_validity: str | None
) -> dict[str, str]:
    """Fakta pesan untuk satu Golden customer; kunci yang tidak tersedia dihilangkan.

    - first_name: token pertama nama CRM (sumber: source.crm_customers).
    - preferred_branch: nama cabang preferensi (source.branches).
    - offer_validity: diisi pemanggil dari jendela konversi K-08 kampanye.
    - points_balance: tidak ada sumber yang disetujui -> selalu dihilangkan.
    Template yang membutuhkan kunci hilang akan ditolak generator (fail-closed).
    """
    facts: dict[str, str] = {}
    source_ids = _mapped_source_ids(db, golden_ref)
    if not source_ids:
        return facts
    crm_rows = _read_source_table(db, "crm_customers", source_ids, "crm_customer_id")
    if crm_rows:
        first_token = str(crm_rows[0]["full_name"]).strip().split(" ")[0]
        if first_token:
            facts["first_name"] = first_token
        branch_code = crm_rows[0].get("preferred_branch_code")
        if branch_code:
            branches = SOURCE_TABLES["branches"]
            try:
                with db.begin_nested():
                    branch_name = db.execute(
                        select(branches.c.branch_name).where(
                            branches.c.branch_code == branch_code
                        )
                    ).scalar()
            except SQLAlchemyError:
                branch_name = None
            if branch_name:
                facts["preferred_branch"] = str(branch_name)
    if offer_validity:
        facts["offer_validity"] = offer_validity
    return facts
