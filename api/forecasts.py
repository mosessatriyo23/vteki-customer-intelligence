"""Revenue forecasting endpoint wired to services.decision.forecasting.projector.

Proyeksi selalu diberi label ASSUMPTION_ONLY dan tetap fail-closed (scenarios=None)
bila belum ada pengukuran COMPUTED, riwayat pendapatan bulanan aktual, atau jumlah
pelanggan treatment yang valid. Tidak pernah mengarang angka forecast.
"""

from __future__ import annotations

import math
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from typing import Any

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from api.database import get_db
from api.models import (
    BatchJob,
    Campaign,
    CampaignContactHistory,
    CampaignMeasurement,
    ModelPredictionRun,
    User,
)
from api.security import require_roles
from api.synthetic_feed import synthetic_feed_enabled
from services.data.ingestion.source_tables import SOURCE_TABLES
from services.decision.forecasting.projector import project_revenue

router = APIRouter(prefix="/forecasts", tags=["revenue forecasting"])
READ_ROLES = ("admin", "analyst", "campaign_manager", "operator")
WIB = timezone(timedelta(hours=7))
REVENUE_VALID_STATUSES = ("COMPLETED", "PARTIAL_REFUND")

SCENARIO_SPECS: tuple[tuple[str, float, float], ...] = (
    ("conservative", 0.5, 0.8),
    ("base", 1.0, 0.9),
    ("optimistic", 1.25, 1.0),
)


def _monthly_revenue_history(db: Session) -> list[float] | None:
    """Aggregate actual_revenue per calendar month (WIB) from source.transactions.

    Returns None if source.transactions cannot be read (fail-closed), or an empty
    list if no valid transactions exist.
    """
    transactions = SOURCE_TABLES["transactions"]
    try:
        with db.begin_nested():
            rows = db.execute(
                select(
                    transactions.c.transaction_datetime,
                    transactions.c.actual_revenue,
                ).where(transactions.c.status.in_(REVENUE_VALID_STATUSES))
            ).all()
    except SQLAlchemyError:
        return None

    totals_by_month: dict[str, float] = defaultdict(float)
    for txn_dt, actual_revenue in rows:
        if txn_dt is None or actual_revenue is None:
            continue
        if isinstance(txn_dt, str):
            try:
                parsed = datetime.fromisoformat(txn_dt.replace("Z", "+00:00"))
            except ValueError:
                continue
        elif isinstance(txn_dt, datetime):
            parsed = txn_dt
        else:
            continue
        aware = (
            parsed if parsed.tzinfo is not None else parsed.replace(tzinfo=timezone.utc)
        )
        month_key = aware.astimezone(WIB).strftime("%Y-%m")
        if isinstance(actual_revenue, bool) or not isinstance(
            actual_revenue, (int, float)
        ):
            continue
        revenue = float(actual_revenue)
        if math.isfinite(revenue) and revenue >= 0:
            totals_by_month[month_key] += revenue

    return [totals_by_month[month] for month in sorted(totals_by_month)]


def _treated_customer_count(db: Session, campaign_id: int) -> int:
    """Return actual treated customer count from persisted contact history or job result."""
    contact_count = (
        db.query(CampaignContactHistory.customer_ref)
        .filter(CampaignContactHistory.campaign_id == campaign_id)
        .distinct()
        .count()
    )
    if contact_count > 0:
        return contact_count

    campaign = db.get(Campaign, campaign_id)
    if campaign is not None and campaign.execution_job_id is not None:
        job = db.get(BatchJob, campaign.execution_job_id)
        if job is not None and isinstance(job.result, dict):
            raw = job.result.get("sent_count") or job.result.get("treatment_count")
            if isinstance(raw, int) and not isinstance(raw, bool) and raw > 0:
                return raw
    return 0


def _model_status_summary(db: Session) -> dict[str, Any]:
    approved_count = (
        db.query(ModelPredictionRun)
        .filter(ModelPredictionRun.usage_approved.is_(True))
        .count()
    )
    return {
        "has_usage_approved_model": approved_count > 0,
        "approved_run_count": approved_count,
        "status": (
            "USAGE_APPROVED_AVAILABLE"
            if approved_count > 0
            else "NO_USAGE_APPROVED_MODEL"
        ),
    }


def build_forecast_response(
    *,
    computed_measurements: int,
    horizon_months: int = 3,
    monthly_history: list[float] | None = None,
    latest_measurement: CampaignMeasurement | None = None,
    treated_customers: int = 0,
    model_status: dict[str, Any] | None = None,
) -> dict[str, Any]:
    horizons = list(range(1, horizon_months + 1))
    base: dict[str, Any] = {
        "label": "ASSUMPTION_ONLY",
        "horizons_months": horizons,
        "currency": "IDR",
        "scenarios": None,
        "assumptions": [],
        "data_source": {
            "computed_measurements": computed_measurements,
            "baseline_table": "source.transactions",
            "measurement_table": "msr.campaign_measurements",
        },
        "model_status": model_status
        or {
            "has_usage_approved_model": False,
            "approved_run_count": 0,
            "status": "UNKNOWN",
        },
        "is_simulated": synthetic_feed_enabled(),
    }
    if computed_measurements == 0 or latest_measurement is None:
        return {
            **base,
            "status": "AWAITING_OUTCOMES",
            "reason": "Belum ada hasil pengukuran kampanye yang terhitung.",
        }

    incremental_value = latest_measurement.incremental_value
    if (
        incremental_value is None
        or not math.isfinite(float(incremental_value))
        or treated_customers <= 0
    ):
        return {
            **base,
            "status": "INSUFFICIENT_BASELINE_DATA",
            "reason": (
                "Pengukuran terhitung tersedia, tetapi jumlah pelanggan treatment "
                "atau nilai incremental belum tersedia untuk menghitung lift per pelanggan."
            ),
            "data_source": {
                **base["data_source"],
                "measurement_id": latest_measurement.id,
                "campaign_id": latest_measurement.campaign_id,
                "source_mode": latest_measurement.source_mode,
                "treated_customers": treated_customers,
            },
        }

    if not monthly_history:
        return {
            **base,
            "status": "INSUFFICIENT_BASELINE_DATA",
            "reason": (
                "Pengukuran terhitung tersedia, tetapi riwayat pendapatan bulanan "
                "dari source.transactions belum tersedia sebagai baseline."
            ),
            "data_source": {
                **base["data_source"],
                "measurement_id": latest_measurement.id,
                "campaign_id": latest_measurement.campaign_id,
                "source_mode": latest_measurement.source_mode,
                "treated_customers": treated_customers,
                "baseline_months_count": 0,
            },
        }

    lift_per_customer = float(incremental_value) / treated_customers
    is_simulated = (
        latest_measurement.source_mode == "simulated" or synthetic_feed_enabled()
    )
    scenarios: dict[str, dict[str, Any]] = {}
    for name, realization, decay in SCENARIO_SPECS:
        projection = project_revenue(
            monthly_revenue_history=monthly_history,
            horizon_months=horizon_months,
            treated_customers=treated_customers,
            incremental_revenue_per_treated_customer=lift_per_customer,
            effect_decay_per_month=decay,
            lift_realization=realization,
            is_provisional=True,
        )
        scenarios[name] = projection.to_dict()

    assumptions = list(scenarios["base"]["assumptions"])
    if is_simulated:
        assumptions.append(
            "SIMULASI: pengukuran atau feed berasal dari lingkungan simulasi/sintetis, "
            "bukan hasil kampanye produksi nyata."
        )

    return {
        **base,
        "status": "COMPUTED_SCENARIOS",
        "reason": (
            f"Proyeksi {horizon_months} bulan dihitung dari {len(monthly_history)} bulan "
            f"riwayat transaksi dan pengukuran kampanye #{latest_measurement.campaign_id} "
            f"({treated_customers} pelanggan treatment)."
        ),
        "scenarios": scenarios,
        "assumptions": assumptions,
        "data_source": {
            **base["data_source"],
            "measurement_id": latest_measurement.id,
            "campaign_id": latest_measurement.campaign_id,
            "metric_name": latest_measurement.metric_name,
            "source_mode": latest_measurement.source_mode,
            "measured_at": latest_measurement.measured_at,
            "baseline_months_count": len(monthly_history),
            "treated_customers": treated_customers,
        },
        "is_simulated": is_simulated,
    }


@router.get("")
def get_forecasts(
    horizon_months: int = Query(default=3, ge=1, le=3),
    db: Session = Depends(get_db),
    _: User = Depends(require_roles(*READ_ROLES)),
) -> dict[str, Any]:
    computed_query = db.query(CampaignMeasurement).filter(
        CampaignMeasurement.measurement_status == "COMPUTED",
        CampaignMeasurement.incremental_value.is_not(None),
    )
    computed_count = computed_query.count()
    latest = (
        computed_query.order_by(
            CampaignMeasurement.measured_at.desc(), CampaignMeasurement.id.desc()
        ).first()
        if computed_count > 0
        else None
    )
    model_status = _model_status_summary(db)
    if latest is None:
        return build_forecast_response(
            computed_measurements=0,
            horizon_months=horizon_months,
            model_status=model_status,
        )

    treated = _treated_customer_count(db, latest.campaign_id)
    history = _monthly_revenue_history(db)
    return build_forecast_response(
        computed_measurements=computed_count,
        horizon_months=horizon_months,
        monthly_history=history,
        latest_measurement=latest,
        treated_customers=treated,
        model_status=model_status,
    )
