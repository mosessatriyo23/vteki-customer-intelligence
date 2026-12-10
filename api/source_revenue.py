"""Read-only company-level revenue baseline forecast from source.transactions.

Only an allowlisted, PUBLISHED generator batch is read (api/source_forecast_scope.py).
Nothing is written; nothing is filled in. Missing months stay unknown.
"""

from __future__ import annotations

import copy
import hashlib
import json
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from api.models import IngestionBatch
from api.source_forecast_scope import approved_batch_ids
from api.source_segments import customer_lifecycles, segment_breakdown
from services.data.ingestion.pg_loader import PostgresIngestionLoader
from services.data.ingestion.source_tables import SOURCE_TABLES
from services.decision.forecasting.source_baseline import (
    InsufficientHistory,
    Month,
    forecast_baseline,
)

JAKARTA = timezone(timedelta(hours=7))
QUALIFYING_STATUSES = ("COMPLETED", "PARTIAL_REFUND")
# Same business fingerprint as services/data/segmentation/snapshot.py.
FINGERPRINT = (
    "source_customer_ref",
    "source_system",
    "branch_code",
    "channel_code",
    "transaction_datetime",
    "gross_amount",
    "discount_amount",
    "net_amount",
    "status",
)
# Exact columns read; scripts/runtime_roles.sql grants exactly these (no PII).
TRANSACTION_COLUMNS = (*FINGERPRINT, "actual_revenue", "source_batch_id")
BATCH_COLUMNS = (
    "batch_id",
    "schema_version",
    "seed",
    "as_of_date",
    "manifest_payload",
    "table_checksums",
    "status",
    "row_counts",
    "published_at",
)
LIMITATIONS = (
    "Pendapatan (actual_revenue, sudah dikurangi refund), bukan laba; biaya, biaya diskon dan margin di luar cakupan.",
    "Dihitung dari data generator sintetis; menggambarkan generatornya, bukan pasar nyata.",
    "Ramalan indikatif, bukan komitmen atau target.",
    "Ramalan per segmen memakai lifecycle terkini batch yang sama, bukan historis; transaksi tanpa identitas terpetakan dihitung terpisah.",
    "Tanpa skenario kampanye: tidak ada lift atau pendapatan inkremental yang ditambahkan.",
    "Bulan parsial dan bulan tanpa transaksi tidak diisi nol; titik yang membutuhkannya dilewati.",
    "Rentang = galat absolut terbesar backtest; bukan interval keyakinan statistik.",
)


class SourceForecastError(Exception):
    def __init__(self, status_code: int, detail: str):
        self.status_code = status_code
        self.detail = detail


def _month_after(month: date) -> date:
    return (month.replace(day=28) + timedelta(days=4)).replace(day=1)


def _local(moment: datetime) -> datetime:
    # SQLite drops offsets; the loader only accepts +07:00 source cells.
    return (
        moment.replace(tzinfo=JAKARTA)
        if moment.tzinfo is None
        else moment.astimezone(JAKARTA)
    )


def _load_batch(db: Session, source_batch_id: str):
    batch = db.execute(
        select(*(getattr(IngestionBatch, name) for name in BATCH_COLUMNS)).where(
            IngestionBatch.batch_id == source_batch_id
        )
    ).first()
    if batch is None:
        raise SourceForecastError(404, "Source batch not found")
    invalid = SourceForecastError(
        409, "Source batch provenance is incomplete or inconsistent"
    )
    manifest = batch.manifest_payload
    try:
        start = _local(datetime.fromisoformat(manifest["observation_period"]["from"]))
        end = _local(datetime.fromisoformat(manifest["observation_period"]["to"]))
        if (
            batch.status != "PUBLISHED"
            or batch.published_at is None
            or manifest["generator"]
            not in {"vteki-synthetic-data", "vteki-offline-source-subset"}
            or manifest["as_of_date"] != batch.as_of_date.isoformat()
            or manifest["tables"] != batch.table_checksums
            or PostgresIngestionLoader.compute_batch_id(manifest) != source_batch_id
            or start > end
            or end.date() != batch.as_of_date
        ):
            raise invalid
        expected_rows = manifest["tables"]["transactions.csv"]["row_count"]
        if expected_rows != batch.row_counts["transactions.csv"]:
            raise invalid
    except (KeyError, TypeError, ValueError, AttributeError):
        raise invalid from None
    return batch, manifest, start, end, expected_rows


# Deterministic provenance-keyed cache for immutable PUBLISHED batches.
# Keyed by engine identity, batch provenance, and live transaction row count
# so any table mutation or separate test database invalidates automatically.
_FORECAST_CACHE: dict[tuple[int, str, int, str, str, int], dict[str, Any]] = {}


def build_source_revenue_forecast(
    db: Session, source_batch_id: str, horizon_months: int = 3
) -> dict[str, Any]:
    if source_batch_id not in approved_batch_ids():
        # 404 (not 403) so the UI never confuses this with an RBAC denial.
        raise SourceForecastError(
            404, "Source batch is not on the revenue-forecast allowlist"
        )
    batch, manifest, start, end, expected_rows = _load_batch(db, source_batch_id)
    transactions_sha256 = str(manifest["tables"]["transactions.csv"]["sha256"])
    table = SOURCE_TABLES["transactions"]
    tx_count = int(
        db.scalar(
            select(func.count()).where(table.c.source_batch_id == source_batch_id)
        )
        or 0
    )
    if tx_count == 0:
        raise SourceForecastError(404, "No source transactions for this batch")
    if tx_count != expected_rows:
        raise SourceForecastError(
            409, "Source batch provenance is incomplete or inconsistent"
        )
    cache_key = (
        id(db.get_bind()),
        source_batch_id,
        horizon_months,
        transactions_sha256,
        batch.published_at.isoformat(),
        tx_count,
    )
    cached = _FORECAST_CACHE.get(cache_key)
    if cached is not None:
        return copy.deepcopy(cached)

    rows = (
        db.execute(
            select(*(table.c[name] for name in TRANSACTION_COLUMNS)).where(
                table.c.source_batch_id == source_batch_id
            )
        )
        .mappings()
        .all()
    )
    if not rows:
        raise SourceForecastError(404, "No source transactions for this batch")
    if len(rows) != expected_rows:
        raise SourceForecastError(
            409, "Source batch provenance is incomplete or inconsistent"
        )

    observed: dict[date, int] = defaultdict(int)
    qualifying: list[tuple[date, str, int]] = []
    seen: dict[tuple, int] = {}
    for row in rows:
        moment = _local(row["transaction_datetime"])
        if not start <= moment <= end or row["actual_revenue"] < 0:
            raise SourceForecastError(
                409, "Source batch provenance is incomplete or inconsistent"
            )
        if not row["source_customer_ref"] or row["status"] not in QUALIFYING_STATUSES:
            continue
        key = tuple(
            moment if f == "transaction_datetime" else row[f] for f in FINGERPRINT
        )
        if key in seen:
            if seen[key] != row["actual_revenue"]:
                raise SourceForecastError(
                    409, "Conflicting duplicate source transactions"
                )
            continue
        seen[key] = row["actual_revenue"]
        observed[moment.date().replace(day=1)] += row["actual_revenue"]
        qualifying.append(
            (moment.date(), row["source_customer_ref"], row["actual_revenue"])
        )

    history: list[dict[str, Any]] = []
    month = start.date().replace(day=1)
    while month <= end.date():
        following = _month_after(month)
        complete = start <= datetime.combine(month, datetime.min.time(), JAKARTA) and (
            end
            >= datetime.combine(following, datetime.min.time(), JAKARTA)
            - timedelta(seconds=1)
        )
        status = (
            "PARTIAL"
            if not complete
            else "COMPLETE" if month in observed else "NO_DATA"
        )
        history.append(
            {
                "month": month.strftime("%Y-%m"),
                "revenue": observed.get(month),
                "observation_status": status,
            }
        )
        month = following

    complete_idx = [
        i for i, h in enumerate(history) if h["observation_status"] != "PARTIAL"
    ]
    if not complete_idx:
        raise SourceForecastError(
            409, "Insufficient history: no complete month observed"
        )
    series = history[complete_idx[0] : complete_idx[-1] + 1]
    try:
        result = forecast_baseline(
            [
                Month(
                    h["month"],
                    h["revenue"] if h["observation_status"] == "COMPLETE" else None,
                )
                for h in series
            ],
            horizon_months,
        )
    except InsufficientHistory as error:
        raise SourceForecastError(409, f"Insufficient history: {error}") from None

    origin = date.fromisoformat(series[-1]["month"] + "-01")
    target = _month_after(origin)
    for projection in result["projections"]:
        projection["month"] = target.strftime("%Y-%m")
        target = _month_after(target)

    segments_payload = segment_breakdown(
        qualifying=qualifying,
        lifecycles=customer_lifecycles(
            db, source_batch_id, [ref for _, ref, _ in qualifying]
        ),
        series=series,
        horizon_months=horizon_months,
        company_observed_total=sum(observed.values()),
    )
    inputs = {
        "batch": source_batch_id,
        "horizon": horizon_months,
        "series": [
            [h["month"], h["revenue"], h["observation_status"]] for h in history
        ],
        "method_version": result["method_version"],
    }
    forecast_id = hashlib.sha256(
        json.dumps(inputs, sort_keys=True).encode()
    ).hexdigest()
    payload = {
        "forecast_id": forecast_id,
        "label": "FORECAST_ESTIMATE",
        "scope": "COMPANY",
        "currency": "IDR",
        "revenue_basis": "actual_revenue",
        "horizon_months": horizon_months,
        "method": result["method"],
        "method_version": result["method_version"],
        "input_window": {
            "from": series[0]["month"],
            "to": series[-1]["month"],
            "months_used": result["input_months"],
        },
        "source": {
            "source_batch_id": source_batch_id,
            "table": "source.transactions",
            "generator": manifest["generator"],
            "as_of_date": batch.as_of_date.isoformat(),
            "observation_from": start.isoformat(),
            "observation_to": end.isoformat(),
            "timezone": "Asia/Jakarta (+07:00)",
            "transactions_sha256": transactions_sha256,
            "rows_read": len(rows),
            "qualifying_transactions": len(seen),
        },
        "monthly_history": history,
        "backtest": result["backtest"],
        "projections": result["projections"],
        "segments": segments_payload,
        "scenario": None,
        "limitations": list(LIMITATIONS),
    }
    if len(_FORECAST_CACHE) >= 32:
        _FORECAST_CACHE.clear()
    _FORECAST_CACHE[cache_key] = copy.deepcopy(payload)
    return payload
