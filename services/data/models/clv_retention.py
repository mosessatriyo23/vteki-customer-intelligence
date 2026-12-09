"""Empirical 12-month retention factor per lifecycle segment (dev, not serving).

Definition (Moses, 2026-12-09; target_definitions v1.5 §2.3 USULAN semantics):
the share of customers in a lifecycle segment at a historical cutoff C who have
at least one qualifying POS transaction (COMPLETED/PARTIAL_REFUND, the same
deduplication as segmentation) in (C, C + 365 days]. Lifecycle comes from the
frozen ``build_segments``/``lifecycle()`` at C. Only cutoffs whose full outcome
window lies inside the generator observation period are accepted. Cells under
``MIN_CELL_CUSTOMERS`` report INSUFFICIENT_DATA and no factor (no default).
No churn score, label file, or ground-truth file is read. The broader
``any_activity`` rate (purchase, completed visit or membership renewal, i.e.
Christ's churn-negation events) is reported alongside as a sensitivity only.
"""

from __future__ import annotations

import json
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path

from services.data.customer360.profile import read
from services.data.segmentation.snapshot import build_segments

VERSION = "clv-retention-lifecycle-12m-empirical-dev-1"
MIN_CELL_CUSTOMERS = 30
HORIZON_DAYS = 365
_FINGERPRINT = (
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


def _no_ground_truth(*paths: Path) -> None:
    for path in paths:
        if any(part.lower() == "ground_truth" for part in Path(path).parts):
            raise ValueError("ground_truth paths are not allowed")


def _mapping(resolution: Path) -> dict[str, str]:
    return {
        r["source_customer_id"]: r["golden_customer_id"]
        for r in read(Path(resolution) / "mapping.csv")
    }


def qualifying_transactions(
    inbound: Path, resolution: Path
) -> list[tuple[str, datetime, int]]:
    """(golden id, moment, actual_revenue) of deduplicated qualifying rows."""
    mapping = _mapping(resolution)
    seen, events = set(), []
    for row in read(Path(inbound) / "transactions.csv"):
        ref = row["source_customer_ref"]
        if not ref or row["status"] not in {"COMPLETED", "PARTIAL_REFUND"}:
            continue
        if ref not in mapping:
            raise ValueError("Unknown transaction customer reference")
        fingerprint = tuple(row[k] for k in _FINGERPRINT)
        if fingerprint in seen:
            continue
        seen.add(fingerprint)
        events.append(
            (
                mapping[ref],
                datetime.fromisoformat(row["transaction_datetime"]),
                int(row["actual_revenue"]),
            )
        )
    return events


def _other_activity(inbound: Path, resolution: Path) -> list[tuple[str, datetime]]:
    mapping = _mapping(resolution)
    events = []
    for filename, field, kind, accepted in (
        ("customer_visits.csv", "visit_datetime", "status", "COMPLETED"),
        ("membership_events.csv", "occurred_at", "event_type", "RENEWAL"),
    ):
        for row in read(Path(inbound) / filename):
            ref = row["source_customer_ref"]
            if ref and row[kind] == accepted:
                events.append((mapping[ref], datetime.fromisoformat(row[field])))
    return events


def retention_from_cohort(
    lifecycle_by_customer: dict[str, str],
    retained: set[str],
    *,
    min_cell: int = MIN_CELL_CUSTOMERS,
) -> dict[str, dict]:
    """Pure per-segment rate; small cells carry no factor."""
    if not retained <= set(lifecycle_by_customer):
        raise ValueError("Retained customers must belong to the cohort")
    cells: dict[str, dict] = {}
    for customer, segment in lifecycle_by_customer.items():
        cell = cells.setdefault(segment, {"customers": 0, "retained": 0})
        cell["customers"] += 1
        cell["retained"] += customer in retained
    for cell in cells.values():
        enough = cell["customers"] >= min_cell
        cell["retention_factor"] = (
            cell["retained"] / cell["customers"] if enough else None
        )
        cell["status"] = "ESTIMATED" if enough else "INSUFFICIENT_DATA"
    return dict(sorted(cells.items()))


def build_retention_table(
    inbound: Path,
    resolution: Path,
    cutoff: datetime,
    *,
    min_cell: int = MIN_CELL_CUSTOMERS,
) -> dict:
    """Lifecycle at ``cutoff`` and 12-month transaction outcome per segment."""
    inbound, resolution = Path(inbound), Path(resolution)
    _no_ground_truth(inbound, resolution)
    if cutoff.utcoffset() != timedelta(hours=7):
        raise ValueError("cutoff must use +07:00")
    manifest = json.loads(
        (inbound / "generation_manifest.json").read_text(encoding="utf-8")
    )
    observation_end = datetime.combine(
        date.fromisoformat(manifest["as_of_date"]),
        time(23, 59, 59),
        tzinfo=timezone(timedelta(hours=7)),
    )
    observation_start = datetime.fromisoformat(manifest["observation_period"]["from"])
    end = cutoff + timedelta(days=HORIZON_DAYS)
    if end > observation_end:
        raise ValueError("12-month outcome window is incomplete for this cutoff")
    segments = build_segments(inbound, resolution, cutoff)
    lifecycle = {r["golden_customer_id"]: r["lifecycle"] for r in segments}
    purchases = qualifying_transactions(inbound, resolution)
    retained = {g for g, t, _ in purchases if cutoff < t <= end and g in lifecycle}
    active = retained | {
        g
        for g, t in _other_activity(inbound, resolution)
        if cutoff < t <= end and g in lifecycle
    }
    table = retention_from_cohort(lifecycle, retained, min_cell=min_cell)
    sensitivity = retention_from_cohort(lifecycle, active, min_cell=min_cell)
    for segment, cell in table.items():
        cell["any_activity_retained"] = sensitivity[segment]["retained"]
        cell["any_activity_rate"] = sensitivity[segment]["retention_factor"]
    return {
        "version": VERSION,
        "cutoff_at": cutoff.isoformat(),
        "outcome_end_at": end.isoformat(),
        "outcome_complete": True,
        "horizon_days": HORIZON_DAYS,
        "min_cell_customers": min_cell,
        "definition": (
            ">=1 deduplicated COMPLETED/PARTIAL_REFUND transaction in "
            "(cutoff, cutoff+365d], per frozen lifecycle segment at cutoff"
        ),
        "history_days_before_cutoff": (cutoff - observation_start).days,
        "rfm_window_days": 365,
        "cohort_customers": len(lifecycle),
        "segments": table,
        "development_only": True,
        "approved": False,
        "_cohort": sorted(lifecycle),
    }
