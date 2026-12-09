"""Pure FRD §9.3 / TRD §9.4 CLV arithmetic; no data access or approvals.

Input actual_revenues must already be eligible, as-of, refund-adjusted observed
revenue for the declared observation period. No churn estimate is inferred here.
"""

import math
from dataclasses import dataclass
from datetime import datetime
from numbers import Real
from typing import Mapping

METHOD_VERSION = "frd-clv-observed-window-forward12m-dev-1"
# Minggu 7 §Langkah 2; deliberately distinct from target_definitions v1.5.
TIER_CUTOFFS = ((1_000_000, "PLATINUM"), (500_000, "GOLD"), (200_000, "SILVER"))
MIN_TRANSACTIONS = 2


@dataclass(frozen=True)
class CLVMethod:
    version: str
    value_cap: int | float
    retention_by_churn_band: Mapping[str, int | float] | None
    retention_authorized: bool = False


def _number(name: str, value: object) -> float:
    if isinstance(value, bool) or not isinstance(value, Real):
        raise ValueError(f"{name} must be a finite number")
    try:
        result = float(value)
    except (OverflowError, ValueError) as exc:
        raise ValueError(f"{name} must be a finite number") from exc
    if not math.isfinite(result):
        raise ValueError(f"{name} must be a finite number")
    return result


def calculate_frd_clv(
    *,
    customer_id: str,
    actual_revenues: list[int | float],
    observation_months: int | float,
    churn_band: str | None,
    churn_model_version: str | None,
    method: CLVMethod,
    computed_at: datetime,
) -> dict[str, object]:
    """Return observed and optional 12-month projected revenue separately.

    ``retention_authorized`` means the supplied *factor table* is authorized
    for calculation, NOT that the CLV method/model is independently approved.
    Each component is independently bounded by ``value_cap``. Tier uses their
    unrounded sum; no shared budget or total cap is applied. Observation dates
    and completeness evidence are caller-owned. TRD smoothing is not implemented.
    """
    if not customer_id or not isinstance(customer_id, str):
        raise ValueError("customer_id is required")
    if not method.version or not isinstance(method.version, str):
        raise ValueError("method.version is required")
    if computed_at.tzinfo is None or computed_at.utcoffset() is None:
        raise ValueError("computed_at must be timezone-aware")
    months = _number("observation_months", observation_months)
    cap = _number("value_cap", method.value_cap)
    if months <= 0 or cap <= 0:
        raise ValueError("observation_months and value_cap must be positive")
    if not isinstance(method.retention_authorized, bool):
        raise ValueError("retention_authorized must be boolean")
    factors = method.retention_by_churn_band
    if factors is not None:
        if not isinstance(factors, Mapping):
            raise ValueError("retention_by_churn_band must be a mapping")
        for band, factor in factors.items():
            if not isinstance(band, str) or not band:
                raise ValueError("retention band must be a nonempty string")
            if not 0 <= _number("retention factor", factor) <= 1:
                raise ValueError("retention factor must be between 0 and 1")
    if churn_band is not None and (not isinstance(churn_band, str) or not churn_band):
        raise ValueError("churn_band must be a nonempty string or None")
    if churn_model_version is not None and (
        not isinstance(churn_model_version, str) or not churn_model_version
    ):
        raise ValueError("churn_model_version must be a nonempty string or None")
    if not isinstance(actual_revenues, list):
        raise ValueError("actual_revenues must be a list")

    capped = False
    observed = 0.0
    for revenue in actual_revenues:
        number = _number("actual_revenue", revenue)
        nonnegative = max(number, 0.0)
        capped |= nonnegative != number
        observed = _number("observed aggregate", observed + nonnegative)
    historical = min(cap, observed)
    capped |= historical < observed

    forward = None
    tier = None
    insufficient = len(actual_revenues) < MIN_TRANSACTIONS
    if insufficient:
        status, reason = "INSUFFICIENT_HISTORY", "TRANSACTION_COUNT_BELOW_2"
    elif not method.retention_authorized or factors is None:
        status, reason = "FORWARD_UNAVAILABLE", "RETENTION_NOT_AUTHORIZED"
    elif churn_band is None or churn_band not in factors:
        status, reason = "FORWARD_UNAVAILABLE", "RETENTION_BAND_UNAVAILABLE"
    else:
        if churn_model_version is None:
            raise ValueError("churn_model_version required for forward projection")
        # Annualize observed purchases from their actual window, not the
        # projection horizon; avg actual revenue * count == observed revenue.
        retention = float(factors[churn_band])
        projected = _number(
            "projected revenue",
            0.0 if retention == 0 else observed * retention / months * 12,
        )
        forward = min(cap, projected)
        capped |= projected > forward
        total = historical + forward
        tier = next((name for cut, name in TIER_CUTOFFS if total >= cut), "BRONZE")
        status, reason = "PROJECTION_CALCULATED_NOT_APPROVED", "METHOD_REVIEW_PENDING"

    return {
        "customer_id": customer_id,
        "historical_value": historical,
        "forward_value": forward,
        "value_horizon_months": 12,
        "observation_months": months,
        "tier_basis": "UNROUNDED_SUM_OF_INDEPENDENTLY_CAPPED_COMPONENTS",
        "value_tier": "INSUFFICIENT_HISTORY" if insufficient else tier,
        "method_version": method.version,
        "computed_at": computed_at,
        "capped_flag": capped,
        "status": status,
        "reason": reason,
        "limitations": (
            "Synthetic generator revenue, not real-market evidence; revenue not profit "
            "or margin. Forward 12-month projection depends on a separately supplied "
            "churn-band retention estimate and inherits its uncertainty; do not compare "
            "across different horizons. No targeting or production approval is implied."
        ),
        "revenue_not_profit": True,
        "method_approved": False,
        "churn_model_version": churn_model_version if forward is not None else None,
    }
