"""Company-level baseline revenue forecast from observed monthly revenue (TRD 12.6).

Pure functions over an ordered monthly series; no I/O, no randomness, so the same
inputs always reproduce the same forecast (FR-FCT-001 acceptance).

Methods
-------
* ``seasonal_naive`` (mandatory baseline): forecast(month) = observed(month - 12).
* ``moving_average_3`` (challenger): forecast = mean of the 3 complete months that end
  at the forecast origin; flat for every horizon (no trend, no seasonality).

The challenger is released only if it beats seasonal naive on a rolling-origin
backtest (lower MAE on the same evaluation points), as required by TRD 12.6.
Otherwise seasonal naive is released. Months that are not fully observed or have no
qualifying transaction are *unknown*; they are never treated as zero and any forecast
or backtest point that needs them is skipped.

The uncertainty range is empirical: point +/- the largest absolute backtest error of the
released method (low clipped at 0). It is not a statistical confidence interval.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional, Sequence

METHOD_VERSION = "source-baseline-v1"
SEASONAL_NAIVE = "seasonal_naive"
MOVING_AVERAGE_3 = "moving_average_3"
SEASON = 12
WINDOW = 3
MIN_BACKTEST_POINTS = 3
MAX_HORIZON = 3


class InsufficientHistory(ValueError):
    """Raised when the observed history cannot support an honest forecast."""


@dataclass(frozen=True)
class Month:
    key: str  # YYYY-MM
    revenue: Optional[int]  # None = unknown (partial or no data), never zero-filled


def _ma3(values: Sequence[Optional[int]], origin: int) -> Optional[float]:
    window = values[origin - WINDOW + 1 : origin + 1]
    if origin - WINDOW + 1 < 0 or any(v is None for v in window):
        return None
    return sum(window) / WINDOW  # type: ignore[arg-type]


def _sn(values: Sequence[Optional[int]], target: int) -> Optional[float]:
    lag = target - SEASON
    if lag < 0 or lag >= len(values) or values[lag] is None:
        return None
    return float(values[lag])  # type: ignore[arg-type]


def _metrics(errors: list[tuple[float, float]]) -> dict:
    if not errors:
        return {"points": 0, "mae": None, "mape": None, "max_abs_error": None}
    absolute = [abs(actual - forecast) for actual, forecast in errors]
    return {
        "points": len(errors),
        "mae": sum(absolute) / len(absolute),
        "mape": sum(a / actual for a, (actual, _) in zip(absolute, errors))
        / len(errors),
        "max_abs_error": max(absolute),
    }


def forecast_baseline(history: Sequence[Month], horizon_months: int) -> dict:
    """``history`` = consecutive complete calendar months, oldest first, ending at the
    last complete month before the cutoff. Returns method, backtest and projections."""
    if not 1 <= horizon_months <= MAX_HORIZON:
        raise ValueError("horizon_months must be 1..3")
    values = [m.revenue for m in history]
    last = len(values) - 1

    # Rolling-origin backtest over every horizon 1..H, same points for both methods.
    pairs: dict[str, list[tuple[float, float]]] = {
        SEASONAL_NAIVE: [],
        MOVING_AVERAGE_3: [],
    }
    for target, actual in enumerate(values):
        if actual is None or actual <= 0:
            continue
        for h in range(1, horizon_months + 1):
            ma = _ma3(values, target - h)
            sn = _sn(values, target)
            if ma is None or sn is None:
                continue
            pairs[MOVING_AVERAGE_3].append((actual, ma))
            pairs[SEASONAL_NAIVE].append((actual, sn))
    metrics = {name: _metrics(errors) for name, errors in pairs.items()}

    sn_ready = all(
        _sn(values, last + h) is not None for h in range(1, horizon_months + 1)
    )
    ma_ready = _ma3(values, last) is not None
    if not sn_ready:
        raise InsufficientHistory(
            "Seasonal-naive baseline needs the same calendar months one year earlier "
            "to be fully observed; missing months are not treated as zero."
        )
    challenger_wins = (
        ma_ready
        and metrics[MOVING_AVERAGE_3]["points"] >= MIN_BACKTEST_POINTS
        and metrics[MOVING_AVERAGE_3]["mae"] < metrics[SEASONAL_NAIVE]["mae"]
    )
    selected = MOVING_AVERAGE_3 if challenger_wins else SEASONAL_NAIVE
    spread = metrics[selected]["max_abs_error"]
    if metrics[selected]["points"] < MIN_BACKTEST_POINTS:
        spread = None  # Too few backtest points: no range is claimed.

    projections = []
    for h in range(1, horizon_months + 1):
        point = (
            _ma3(values, last)
            if selected == MOVING_AVERAGE_3
            else _sn(values, last + h)
        )
        assert point is not None
        projections.append(
            {
                "horizon": h,
                "point_forecast": point,
                "interval_low": None if spread is None else max(0.0, point - spread),
                "interval_high": None if spread is None else point + spread,
            }
        )
    if selected == MOVING_AVERAGE_3:
        input_months = [m.key for m in history[-WINDOW:]]
    else:
        input_months = [
            history[last + h - SEASON].key for h in range(1, horizon_months + 1)
        ]
    return {
        "method": selected,
        "method_version": METHOD_VERSION,
        "input_months": input_months,
        "backtest": {
            "kind": "rolling_origin",
            "horizons": list(range(1, horizon_months + 1)),
            "min_points_to_release_challenger": MIN_BACKTEST_POINTS,
            "metrics": [
                {"method": name, **values_} for name, values_ in metrics.items()
            ],
        },
        "projections": projections,
    }
