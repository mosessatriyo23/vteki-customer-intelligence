"""Forecast revenue per segmen dan skenario kampanye (FR-FCT-001, FR-FCT-002).

Segmen = lifecycle TERKINI dari snapshot segmentasi pada batch sumber yang sama,
dipetakan ke transaksi lewat identity mapping batch tersebut. Ini bukan lifecycle
historis per bulan; batasannya dinyatakan di `basis`. Setiap transaksi yang tidak
terpetakan dihitung terpisah (tidak dibuang).

Skenario TIDAK pernah menjadi angka utama: tidak ada eksperimen yang bisa dikutip
(outcome dan kelompok kontrol belum tercatat), jadi label selalu ASSUMPTION_ONLY.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import date, timedelta
from typing import Any, Iterable

from sqlalchemy import select
from sqlalchemy.orm import Session

from api.models import RFMLifecycleSnapshot, SourceIdentityMapping
from services.decision.forecasting.projector import project_revenue
from services.decision.forecasting.source_baseline import (
    InsufficientHistory,
    Month,
    forecast_baseline,
)

SEGMENT_BASIS = (
    "Segmen = lifecycle terkini dari snapshot segmentasi batch yang sama, "
    "bukan lifecycle historis per bulan."
)
UNMAPPED = "UNMAPPED_CUSTOMER"
NO_SNAPSHOT = "NO_SEGMENT_SNAPSHOT"
SCENARIO_LABEL = "ASSUMPTION_ONLY"
SCENARIO_NOTE = (
    "Skenario kampanye tidak memakai eksperimen yang dikutip: outcome dan kelompok "
    "kontrol belum tercatat. Angka ini adalah asumsi pengguna, bukan dampak terukur, "
    "dan tidak dihitung ke angka utama."
)


def _month_after(month: date) -> date:
    return (month.replace(day=28) + timedelta(days=4)).replace(day=1)


def _latest_lifecycles(db: Session, source_batch_id: str) -> dict[str, str]:
    """Lifecycle terbaru per Golden customer, hanya dari batch yang dipin."""
    latest: dict[str, str] = {}
    rows = db.execute(
        select(RFMLifecycleSnapshot.golden_customer_id, RFMLifecycleSnapshot.lifecycle)
        .where(RFMLifecycleSnapshot.source_batch_id == source_batch_id)
        .order_by(
            RFMLifecycleSnapshot.golden_customer_id,
            RFMLifecycleSnapshot.cutoff_at.desc(),
            RFMLifecycleSnapshot.generated_at.desc(),
            RFMLifecycleSnapshot.id.desc(),
        )
    )
    for golden_id, lifecycle in rows:
        latest.setdefault(golden_id, lifecycle)
    return latest


def customer_lifecycles(
    db: Session, source_batch_id: str, refs: Iterable[str]
) -> dict[str, str]:
    """source_customer_ref -> lifecycle terkini (atau penanda pengecualian).

    Mapping dan snapshot dibatasi ke `source_batch_id` agar batch lain tidak
    pernah mewarnai forecast batch ini.
    """
    ref_list = sorted(set(refs))
    if not ref_list:
        return {}
    mapping: dict[str, str] = {
        source_id: golden_id
        for source_id, golden_id in db.execute(
            select(
                SourceIdentityMapping.source_customer_id,
                SourceIdentityMapping.golden_customer_id,
            ).where(
                SourceIdentityMapping.source_customer_id.in_(ref_list),
                SourceIdentityMapping.source_batch_id == source_batch_id,
            )
        )
    }
    latest = _latest_lifecycles(db, source_batch_id) if mapping else {}
    result: dict[str, str] = {}
    for ref in ref_list:
        golden = mapping.get(ref)
        if golden is None:
            result[ref] = UNMAPPED
            continue
        result[ref] = latest.get(golden, NO_SNAPSHOT)
    return result


def segment_breakdown(
    *,
    qualifying: list[tuple[date, str, int]],
    lifecycles: dict[str, str],
    series: list[dict[str, Any]],
    horizon_months: int,
    company_observed_total: int,
) -> dict[str, Any]:
    """Forecast per segmen di atas deret bulanan perusahaan yang sudah dipangkas.

    `series` adalah daftar {"month", "observation_status"} seperti pada company
    forecast. Pendapatan di bulan PARTIAL/NO_DATA tidak diisi nol.
    """
    observed: dict[tuple[str, str], int] = defaultdict(int)
    segment_totals: dict[str, int] = defaultdict(int)
    for moment, ref, revenue in qualifying:
        segment = lifecycles.get(ref, UNMAPPED)
        month = moment.strftime("%Y-%m")
        observed[(segment, month)] += revenue
        segment_totals[segment] += revenue

    complete = {h["month"]: h["observation_status"] == "COMPLETE" for h in series}
    origin = date.fromisoformat(series[-1]["month"] + "-01")
    target_months: list[str] = []
    target = _month_after(origin)
    for _ in range(horizon_months):
        target_months.append(target.strftime("%Y-%m"))
        target = _month_after(target)

    items: list[dict[str, Any]] = []
    for segment in sorted(
        s for s in segment_totals if s not in {UNMAPPED, NO_SNAPSHOT}
    ):
        history = [
            Month(
                h["month"],
                observed.get((segment, h["month"])) if complete[h["month"]] else None,
            )
            for h in series
        ]
        try:
            result = forecast_baseline(history, horizon_months)
        except InsufficientHistory as error:
            items.append(
                {
                    "segment": segment,
                    "status": "EXCLUDED_INSUFFICIENT_HISTORY",
                    "reason": str(error),
                    "observed_total": segment_totals[segment],
                }
            )
            continue
        for projection, month in zip(result["projections"], target_months):
            projection["month"] = month
        items.append(
            {
                "segment": segment,
                "status": "FORECASTED",
                "observed_total": segment_totals[segment],
                "method_version": result["method_version"],
                "projections": result["projections"],
                "backtest": result["backtest"],
            }
        )

    all_total = sum(segment_totals.values())
    return {
        "status": "AVAILABLE",
        "basis": SEGMENT_BASIS,
        "items": items,
        "unmapped_revenue": segment_totals.get(UNMAPPED, 0),
        "no_snapshot_revenue": segment_totals.get(NO_SNAPSHOT, 0),
        "reconciliation": {
            "segments_and_unmapped_total": all_total,
            "company_observed_total": company_observed_total,
            "matches_company_total": all_total == company_observed_total,
        },
    }


def build_scenario(
    *,
    monthly_history: list[float],
    horizon_months: int,
    planned_audience_size: int,
    assumed_incremental_revenue_per_customer: float,
) -> dict[str, Any]:
    """Skenario dampak kampanye sebagai baris terpisah, selalu ASSUMPTION_ONLY."""
    try:
        result = project_revenue(
            monthly_revenue_history=monthly_history,
            horizon_months=horizon_months,
            treated_customers=planned_audience_size,
            incremental_revenue_per_treated_customer=(
                assumed_incremental_revenue_per_customer
            ),
            is_provisional=True,
        )
    except ValueError as error:
        return {
            "label": SCENARIO_LABEL,
            "status": "NOT_AVAILABLE",
            "reason": str(error),
            "excluded_from_headline": True,
        }
    return {
        "label": SCENARIO_LABEL,
        "status": "AVAILABLE",
        "excluded_from_headline": True,
        "inputs": {
            "planned_audience_size": planned_audience_size,
            "assumed_incremental_revenue_per_customer": (
                assumed_incremental_revenue_per_customer
            ),
            "cited_experiment": None,
        },
        "note": SCENARIO_NOTE,
        "projection": result.to_dict(),
    }
