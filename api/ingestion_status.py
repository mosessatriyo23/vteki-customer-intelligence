"""Status ingest dan kualitas data per batch (Item #6, FRD FR-CDI-001).

Read-only. Hanya membaca kolom ringkasan di `stg.ingestion_batches` dan jumlah baris
di `stg.ingestion_raw_rows`. Payload mentah TIDAK pernah dibaca (dapat memuat PII).

Batasan yang dinyatakan, bukan disembunyikan:
- Loader menolak batch yang gagal validasi SEBELUM menulis ke database, sehingga
  jumlah baris ditolak dan karantina tidak tersedia di sini. Hanya batch yang
  diterima (STAGED/PUBLISHED) yang tersimpan.
- Metrik kualitas per metrik (kelengkapan, validitas, dst.) belum disimpan ke tabel,
  sehingga tidak ditampilkan sebagai angka.
"""

from datetime import date, datetime
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Path, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from api.database import get_db
from api.models import IngestionBatch, IngestionRawRow, User
from api.security import require_roles

router = APIRouter(prefix="/ingestion", tags=["customer data integration"])
READ_ROLES = ("admin", "analyst")

NOT_PERSISTED_NOTE = (
    "Batch yang gagal validasi tidak disimpan ke database, sehingga jumlah baris "
    "ditolak dan karantina tidak tersedia di layar ini."
)
QUALITY_METRICS_NOTE = (
    "Metrik kualitas per metrik belum disimpan sebagai tabel; yang ditampilkan adalah "
    "jumlah baris per tabel dan konsistensinya terhadap manifest."
)


def _iso(value: datetime | date | None) -> str | None:
    return value.isoformat() if value is not None else None


def _manifest_summary(manifest: dict[str, Any]) -> dict[str, Any]:
    period = manifest.get("observation_period") or {}
    return {
        "generator": manifest.get("generator"),
        "seed": manifest.get("seed"),
        "as_of_date": manifest.get("as_of_date"),
        "observation_from": period.get("from"),
        "observation_to": period.get("to"),
    }


def _table_rows(
    batch: IngestionBatch, raw_counts: dict[str, int]
) -> list[dict[str, Any]]:
    manifest_tables = batch.table_checksums or {}
    loaded_counts = batch.row_counts or {}
    names = sorted(set(manifest_tables) | set(loaded_counts))
    rows: list[dict[str, Any]] = []
    for name in names:
        expected = (manifest_tables.get(name) or {}).get("row_count")
        loaded = loaded_counts.get(name)
        rows.append(
            {
                "table": name,
                "expected_rows": expected,
                "loaded_rows": loaded,
                "staged_raw_rows": raw_counts.get(name, 0),
                "row_count_consistent": (
                    expected is not None and loaded is not None and expected == loaded
                ),
                "sha256": (manifest_tables.get(name) or {}).get("sha256"),
            }
        )
    return rows


def _batch_summary(batch: IngestionBatch) -> dict[str, Any]:
    loaded_total = sum((batch.row_counts or {}).values())
    return {
        "batch_id": batch.batch_id,
        "status": batch.status,
        "schema_version": batch.schema_version,
        "as_of_date": _iso(batch.as_of_date),
        "loaded_at": _iso(batch.loaded_at),
        "published_at": _iso(batch.published_at),
        "loaded_rows_total": loaded_total,
        "table_count": len(batch.row_counts or {}),
    }


@router.get("/batches")
def list_ingestion_batches(
    limit: int = Query(default=20, ge=1, le=100),
    db: Session = Depends(get_db),
    _: User = Depends(require_roles(*READ_ROLES)),
) -> dict[str, Any]:
    batches = (
        db.execute(
            select(IngestionBatch)
            .order_by(IngestionBatch.loaded_at.desc(), IngestionBatch.batch_id)
            .limit(limit)
        )
        .scalars()
        .all()
    )
    return {
        "empty": len(batches) == 0,
        "empty_message": (
            "Belum ada batch yang dimuat ke database. Pemuatan dilakukan lewat "
            "pipeline ingest; halaman ini tidak mengarang data."
            if not batches
            else None
        ),
        "not_persisted_note": NOT_PERSISTED_NOTE,
        "batches": [_batch_summary(batch) for batch in batches],
    }


@router.get("/batches/{batch_id}")
def get_ingestion_batch(
    batch_id: str = Path(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9._-]+$"),
    db: Session = Depends(get_db),
    _: User = Depends(require_roles(*READ_ROLES)),
) -> dict[str, Any]:
    batch = db.get(IngestionBatch, batch_id)
    if batch is None:
        raise HTTPException(status_code=404, detail="Batch ingest tidak ditemukan")

    raw_counts = dict(
        db.execute(
            select(IngestionRawRow.table_name, func.count())
            .where(IngestionRawRow.batch_id == batch_id)
            .group_by(IngestionRawRow.table_name)
        ).all()
    )
    tables = _table_rows(batch, {str(k): int(v) for k, v in raw_counts.items()})
    consistent = all(row["row_count_consistent"] for row in tables) if tables else False

    return {
        **_batch_summary(batch),
        "manifest": _manifest_summary(batch.manifest_payload or {}),
        "rejection_reasons": batch.rejection_reasons,
        "tables": tables,
        "row_counts_consistent_with_manifest": consistent,
        "validation_state": (
            "VALIDATED_AND_LOADED"
            if batch.status in {"STAGED", "PUBLISHED"} and consistent
            else "NEEDS_REVIEW"
        ),
        "not_persisted_note": NOT_PERSISTED_NOTE,
        "quality_metrics_note": QUALITY_METRICS_NOTE,
    }
