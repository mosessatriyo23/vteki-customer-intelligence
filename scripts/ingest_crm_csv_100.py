"""Deterministic 100-customer validation and ingest from root crm_customers.csv.

Safety & Governance rules:
- Uses ONLY the specified source CSV (default: ./crm_customers.csv).
- Refuses to run in production (APP_ENV=production or VERCEL_ENV=production).
- Selects exactly 100 customers deterministically: sorted by crm_customer_id ASC, first 100.
- Never prints names, emails, phone numbers, or other customer PII to stdout/logs.
- Keeps identity status strictly PROVISIONAL and model scores/CLV/churn NULL (fail-closed).
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import sys
import uuid
from dataclasses import dataclass
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

_REPO_ROOT = str(Path(__file__).resolve().parents[1])
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

from pydantic import EmailStr, TypeAdapter, ValidationError  # noqa: E402
from sqlalchemy import insert, select  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from api.database import SessionLocal  # noqa: E402
from api.models import (  # noqa: E402
    Customer,
    GoldenCustomer,
    IngestionBatch,
    ProfileSnapshot,
    RegistryVersion,
    SourceIdentityMapping,
)
from services.data.ingestion.source_tables import SOURCE_TABLES  # noqa: E402

REQUIRED_HEADERS: tuple[str, ...] = (
    "crm_customer_id",
    "full_name",
    "birth_month",
    "gender",
    "city",
    "join_date",
    "preferred_branch_code",
    "status",
    "source_updated_at",
)
SELECTION_METHOD = "sorted_crm_customer_id_asc_first_100"
TARGET_COUNT = 100
GOLDEN_UUID_NAMESPACE = uuid.UUID("7f3b5c0e-2b5c-4c8d-9b36-5f7e1c4a8d21")


@dataclass(frozen=True)
class CsvValidationSummary:
    source_file: str
    source_sha256: str
    source_row_count: int
    selected_count: int
    selection_method: str
    cutoff_at: datetime
    selected_rows: tuple[dict[str, str], ...]


_EMAIL_ADAPTER: TypeAdapter[EmailStr] = TypeAdapter(EmailStr)


def _safe_core_email(raw_email: str, cid: str) -> str:
    candidate = raw_email.strip()
    if candidate:
        try:
            return str(_EMAIL_ADAPTER.validate_python(candidate))
        except ValidationError:
            pass
    return f"no-email-{cid.lower()}@example.com"


def validate_and_select_100(
    csv_path: Path, *, limit: int = TARGET_COUNT
) -> CsvValidationSummary:
    """Validate CSV headers, uniqueness, and required fields; return deterministic 100 rows."""
    if not csv_path.is_file():
        raise FileNotFoundError(f"Source CSV not found: {csv_path}")

    raw_bytes = csv_path.read_bytes()
    source_sha256 = hashlib.sha256(raw_bytes).hexdigest()

    with csv_path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        headers = tuple(reader.fieldnames or ())
        missing_headers = [col for col in REQUIRED_HEADERS if col not in headers]
        if missing_headers:
            raise ValueError(f"Missing required CSV headers: {missing_headers}")
        rows = list(reader)

    if len(rows) < limit:
        raise ValueError(
            f"Source CSV has only {len(rows)} rows; at least {limit} required."
        )

    seen_ids: set[str] = set()
    cleaned_rows: list[dict[str, str]] = []
    max_updated_at: datetime | None = None

    for idx, row in enumerate(rows, start=2):
        cid = (row.get("crm_customer_id") or "").strip()
        if not cid:
            raise ValueError(f"Empty crm_customer_id at CSV line {idx}")
        if cid in seen_ids:
            raise ValueError(f"Duplicate crm_customer_id detected at CSV line {idx}")
        seen_ids.add(cid)

        for req_col in REQUIRED_HEADERS:
            if not (row.get(req_col) or "").strip():
                raise ValueError(f"Missing required value '{req_col}' at line {idx}")

        parsed_updated = datetime.fromisoformat(
            row["source_updated_at"].strip().replace("Z", "+00:00")
        )
        if parsed_updated.tzinfo is None:
            parsed_updated = parsed_updated.replace(tzinfo=timezone.utc)
        if max_updated_at is None or parsed_updated > max_updated_at:
            max_updated_at = parsed_updated

        cleaned_rows.append({k: (v or "").strip() for k, v in row.items() if k})

    cleaned_rows.sort(key=lambda r: r["crm_customer_id"])
    selected = tuple(cleaned_rows[:limit])
    assert max_updated_at is not None

    return CsvValidationSummary(
        source_file=csv_path.name,
        source_sha256=source_sha256,
        source_row_count=len(cleaned_rows),
        selected_count=len(selected),
        selection_method=SELECTION_METHOD,
        cutoff_at=max_updated_at,
        selected_rows=selected,
    )


def ingest_selected_100(
    db: Session,
    summary: CsvValidationSummary,
    *,
    batch_id: str | None = None,
) -> dict[str, Any]:
    """Ingest exact 100 validated customers into source, identity, customer360, and core.

    Keeps identity_status='PROVISIONAL' and ltv/churn_risk/next_best_action=None.
    """
    if (
        os.getenv("APP_ENV", "").strip().lower() == "production"
        or os.getenv("VERCEL_ENV", "").strip().lower() == "production"
    ):
        raise RuntimeError("Refusing to ingest CSV in production environment.")

    now = datetime.now(timezone.utc)
    resolved_batch_id = batch_id or f"crm-csv-100-{summary.source_sha256[:12]}"
    registry_version = "csv-intake-provisional-v1"
    rule_version = "c360-csv-intake-v1"

    try:
        return _ingest_selected_100_tx(
            db,
            summary,
            now=now,
            resolved_batch_id=resolved_batch_id,
            registry_version=registry_version,
            rule_version=rule_version,
        )
    except Exception:
        db.rollback()
        raise


def _ingest_selected_100_tx(
    db: Session,
    summary: CsvValidationSummary,
    *,
    now: datetime,
    resolved_batch_id: str,
    registry_version: str,
    rule_version: str,
) -> dict[str, Any]:

    if db.get(IngestionBatch, resolved_batch_id) is None:
        db.add(
            IngestionBatch(
                batch_id=resolved_batch_id,
                schema_version="crm-csv-v1",
                as_of_date=summary.cutoff_at.date(),
                manifest_payload={
                    "source_file": summary.source_file,
                    "source_sha256": summary.source_sha256,
                    "source_row_count": summary.source_row_count,
                    "selected_count": summary.selected_count,
                    "selection_method": summary.selection_method,
                    "cutoff_at": summary.cutoff_at.isoformat(),
                },
                table_checksums={"crm_customers.csv": summary.source_sha256},
                status="PUBLISHED",
                row_counts={"crm_customers": summary.selected_count},
                loaded_at=now,
            )
        )
        db.flush()

    if db.get(RegistryVersion, registry_version) is None:
        db.add(
            RegistryVersion(
                version_tag=registry_version,
                algorithm="deterministic_uuid5_provisional",
                description="Provisional intake from validated crm_customers.csv subset (100 rows).",
            )
        )
        db.flush()

    branches_tbl = SOURCE_TABLES["branches"]
    crm_tbl = SOURCE_TABLES["crm_customers"]

    existing_branches = set(
        db.execute(select(branches_tbl.c.branch_code)).scalars().all()
    )
    needed_branches = sorted(
        {
            row["preferred_branch_code"]
            for row in summary.selected_rows
            if row["preferred_branch_code"] not in existing_branches
        }
    )
    if needed_branches:
        db.execute(
            insert(branches_tbl).values(
                [
                    {
                        "branch_code": code,
                        "branch_name": f"Branch {code}",
                        "city": "UNKNOWN",
                        "region": "UNKNOWN",
                        "active_flag": True,
                        "source_batch_id": resolved_batch_id,
                        "created_at": now,
                    }
                    for code in needed_branches
                ]
            )
        )

    existing_crm = set(db.execute(select(crm_tbl.c.crm_customer_id)).scalars().all())
    inserted_source = 0
    inserted_snapshots = 0
    inserted_core = 0

    for row in summary.selected_rows:
        cid = row["crm_customer_id"]
        golden_id = str(uuid.uuid5(GOLDEN_UUID_NAMESPACE, cid))
        join_dt = date.fromisoformat(row["join_date"])
        updated_dt = datetime.fromisoformat(
            row["source_updated_at"].replace("Z", "+00:00")
        )
        if updated_dt.tzinfo is None:
            updated_dt = updated_dt.replace(tzinfo=timezone.utc)

        if cid not in existing_crm:
            db.execute(
                insert(crm_tbl).values(
                    crm_customer_id=cid,
                    full_name=row["full_name"],
                    phone_raw=row.get("phone_raw") or None,
                    email_raw=row.get("email_raw") or None,
                    birth_month=int(row["birth_month"]),
                    gender=row["gender"][:1],
                    city=row["city"],
                    member_code=row.get("member_code") or None,
                    membership_tier=row.get("membership_tier") or None,
                    join_date=join_dt,
                    preferred_branch_code=row["preferred_branch_code"],
                    status=row["status"],
                    source_updated_at=updated_dt,
                    source_batch_id=resolved_batch_id,
                    created_at=now,
                )
            )
            inserted_source += 1

        if db.get(GoldenCustomer, golden_id) is None:
            db.add(
                GoldenCustomer(
                    golden_customer_id=golden_id,
                    first_source_batch_id=resolved_batch_id,
                    anchor_source_id=cid,
                    status="PROVISIONAL",
                )
            )
            db.flush()

        existing_map = db.scalar(
            select(SourceIdentityMapping).where(
                SourceIdentityMapping.source_customer_id == cid,
                SourceIdentityMapping.source_batch_id == resolved_batch_id,
                SourceIdentityMapping.registry_version == registry_version,
            )
        )
        if existing_map is None:
            db.add(
                SourceIdentityMapping(
                    source_customer_id=cid,
                    golden_customer_id=golden_id,
                    registry_version=registry_version,
                    source_batch_id=resolved_batch_id,
                    assignment_type="EXACT_SOURCE_ID",
                )
            )

        existing_snap = db.scalar(
            select(ProfileSnapshot).where(
                ProfileSnapshot.golden_customer_id == golden_id,
                ProfileSnapshot.source_batch_id == resolved_batch_id,
                ProfileSnapshot.identity_registry_version == registry_version,
                ProfileSnapshot.rule_version == rule_version,
            )
        )
        if existing_snap is None:
            db.add(
                ProfileSnapshot(
                    golden_customer_id=golden_id,
                    cutoff_at=summary.cutoff_at,
                    generated_at=now,
                    identity_registry_version=registry_version,
                    rule_version=rule_version,
                    source_batch_id=resolved_batch_id,
                    identity_status="PROVISIONAL",
                    first_join_date=join_dt,
                    source_identity_count=1,
                    transaction_count=0,
                    retained_revenue=0,
                    visit_count=0,
                    renewal_count=0,
                )
            )
            inserted_snapshots += 1

        existing_cust = db.scalar(select(Customer).where(Customer.customer_code == cid))
        if existing_cust is None:
            safe_email = _safe_core_email(row.get("email_raw") or "", cid)
            tier = (row.get("membership_tier") or "").strip().upper() or "UNSPECIFIED"
            db.add(
                Customer(
                    customer_code=cid,
                    full_name=row["full_name"],
                    email=safe_email,
                    segment=tier,
                    ltv=None,
                    churn_risk=None,
                    next_best_action=None,
                    golden_customer_id=golden_id,
                    is_demo=False,
                    source_type="csv_intake",
                )
            )
            inserted_core += 1

    db.commit()
    return {
        "source_file": summary.source_file,
        "source_sha256": summary.source_sha256,
        "source_row_count": summary.source_row_count,
        "selected_count": summary.selected_count,
        "selection_method": summary.selection_method,
        "batch_id": resolved_batch_id,
        "cutoff_at": summary.cutoff_at.isoformat(),
        "inserted_source": inserted_source,
        "inserted_snapshots": inserted_snapshots,
        "inserted_core": inserted_core,
        "identity_status": "PROVISIONAL",
    }


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Validate and deterministically ingest 100 customers from crm_customers.csv."
    )
    parser.add_argument(
        "--csv",
        type=Path,
        default=Path("crm_customers.csv"),
        help="Path to crm_customers.csv (default: ./crm_customers.csv)",
    )
    args = parser.parse_args()
    summary = validate_and_select_100(args.csv)
    with SessionLocal() as db:
        result = ingest_selected_100(db, summary)
    # Metadata only — never log PII or contact fields.
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
