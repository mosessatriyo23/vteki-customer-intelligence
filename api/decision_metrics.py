"""Agregasi keputusan NBA untuk ringkasan UI (Iterasi 4).

Semua angka berasal dari baris database nyata. Bila tidak ada data, nilai rata-rata
dan proyeksi dikembalikan `None` (UI menulis "Kosong"), bukan angka contoh.
"""

from __future__ import annotations

import math
from collections import Counter
from typing import Any, Iterable, Sequence

from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from api.models import Customer, ModelPredictionRecord, ModelPredictionRun, NBADecision

DECISION_WINDOW_LIMIT = 1000
SCORE_WINDOW_LIMIT = 1000
TOP_ACTION_COUNT = 5
NO_ACTION = "NO_ACTION"
HIGH_RISK_BANDS = frozenset({"HIGH", "VERY_HIGH"})


def _finite_number(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    number = float(value)
    return number if math.isfinite(number) else None


def aggregate_decisions(decisions: Sequence[NBADecision]) -> dict[str, Any]:
    """Ringkasan keputusan: aksi teratas, rasio NO_ACTION, alasan supresi, dan EV."""
    total = len(decisions)
    status_counts: Counter[str] = Counter()
    action_counts: Counter[str] = Counter()
    suppression: Counter[str] = Counter()
    serving_ready = 0
    ev_values: list[float] = []
    simulated = 0

    for decision in decisions:
        rationale = decision.rationale if isinstance(decision.rationale, dict) else {}
        status_counts[decision.status] += 1
        action = decision.recommended_action
        if action == NO_ACTION:
            reason = rationale.get("no_action_reason")
            suppression[str(reason) if reason else "TIDAK_DIKETAHUI"] += 1
        else:
            action_counts[action] += 1

        if rationale.get("is_simulated") is True:
            simulated += 1
        if rationale.get("serving_ready") is True:
            serving_ready += 1
            ev = _finite_number(rationale.get("expected_value"))
            if ev is not None:
                ev_values.append(ev)

    no_action_count = sum(suppression.values())
    active_count = total - no_action_count
    top_actions = sorted(action_counts.items(), key=lambda item: (-item[1], item[0]))[
        :TOP_ACTION_COUNT
    ]

    return {
        "total_evaluated": total,
        "by_status": dict(sorted(status_counts.items())),
        "top_actions": [
            {"action": name, "count": count} for name, count in top_actions
        ],
        "no_action_count": no_action_count,
        "active_count": active_count,
        "no_action_ratio": (no_action_count / total) if total else None,
        "suppression_breakdown": [
            {"reason": reason, "count": count}
            for reason, count in sorted(
                suppression.items(), key=lambda item: (-item[1], item[0])
            )
        ],
        "serving_ready_count": serving_ready,
        "expected_value_count": len(ev_values),
        # Proyeksi EV hanya dari keputusan serving_ready dengan EV angka (bukan NO_ACTION kosong).
        "expected_value_total": round(sum(ev_values), 2) if ev_values else None,
        "simulated_count": simulated,
        "is_simulated": simulated > 0,
    }


def aggregate_score_records(
    rows: Iterable[Any],
) -> dict[str, Any]:
    """Ringkasan skor churn dari run yang sudah diberi izin pakai (usage_approved)."""
    records = 0
    high_risk = 0
    clv_values: list[float] = []
    simulated = 0
    for row in rows:
        if len(row) == 3:
            band, source_raw, manifest_raw = row
        else:
            record, run = row
            band = record.band
            source_raw = record.source_record
            manifest_raw = run.manifest
        records += 1
        if band in HIGH_RISK_BANDS:
            high_risk += 1
        source = source_raw if isinstance(source_raw, dict) else {}
        clv = _finite_number(source.get("clv_amount"))
        if clv is not None:
            clv_values.append(clv)
        manifest = manifest_raw if isinstance(manifest_raw, dict) else {}
        if manifest.get("is_simulated") is True or source.get("is_simulated") is True:
            simulated += 1
    return {
        "records": records,
        "high_churn_count": high_risk if records else None,
        "avg_clv_amount": (
            round(sum(clv_values) / len(clv_values), 2) if clv_values else None
        ),
        "clv_count": len(clv_values),
        "simulated_count": simulated,
        "is_simulated": simulated > 0,
    }


def load_approved_score_overview(db: Session) -> dict[str, Any]:
    try:
        with db.begin_nested():
            stmt = (
                select(
                    ModelPredictionRecord.band,
                    ModelPredictionRecord.source_record,
                    ModelPredictionRun.manifest,
                )
                .join(
                    ModelPredictionRun,
                    ModelPredictionRun.id == ModelPredictionRecord.run_id,
                )
                .where(
                    ModelPredictionRun.usage_approved.is_(True),
                    ModelPredictionRun.prediction_type == "CHURN",
                )
                .order_by(ModelPredictionRecord.id.desc())
                .limit(SCORE_WINDOW_LIMIT)
            )
            rows = db.execute(stmt).all()
    except SQLAlchemyError:
        return {
            "records": 0,
            "high_churn_count": None,
            "avg_clv_amount": None,
            "clv_count": 0,
            "simulated_count": 0,
            "is_simulated": False,
        }
    return aggregate_score_records(rows)


def load_recent_decisions(db: Session) -> Sequence[Any]:
    stmt = (
        select(
            NBADecision.status,
            NBADecision.recommended_action,
            NBADecision.rationale,
        )
        .join(Customer, Customer.id == NBADecision.customer_id)
        .where(Customer.is_demo.is_(False))
        .order_by(NBADecision.id.desc())
        .limit(DECISION_WINDOW_LIMIT)
    )
    return db.execute(stmt).all()


def summarize_for_api(db: Session) -> dict[str, Any]:
    decisions = load_recent_decisions(db)
    return {
        "window_limit": DECISION_WINDOW_LIMIT,
        "window_size": len(decisions),
        **aggregate_decisions(decisions),
        "score_overview": load_approved_score_overview(db),
    }


def monitoring_metrics_for_api(db: Session) -> dict[str, Any]:
    decisions = load_recent_decisions(db)
    summary = aggregate_decisions(decisions)
    return {
        "window_limit": DECISION_WINDOW_LIMIT,
        "window_size": len(decisions),
        "total_evaluated": summary["total_evaluated"],
        "top_actions": summary["top_actions"],
        "suppression_breakdown": summary["suppression_breakdown"],
        "no_action_vs_active": {
            "no_action": summary["no_action_count"],
            "active": summary["active_count"],
            "no_action_ratio": summary["no_action_ratio"],
        },
        "ev_projection": {
            "serving_ready_count": summary["serving_ready_count"],
            "expected_value_count": summary["expected_value_count"],
            "expected_value_total": summary["expected_value_total"],
            "scope": "Hanya keputusan serving_ready dengan expected_value angka.",
        },
        "is_simulated": summary["is_simulated"],
        "simulated_count": summary["simulated_count"],
    }
