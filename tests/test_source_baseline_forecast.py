"""Pure method tests for services/decision/forecasting/source_baseline.py.

Inputs are abstract unit series (not business data) to pin the method's arithmetic.
"""

import pytest

from services.decision.forecasting.source_baseline import (
    InsufficientHistory,
    Month,
    forecast_baseline,
)


def series(values):
    return [Month(f"m{i:02d}", v) for i, v in enumerate(values)]


def test_seasonal_naive_released_when_challenger_not_better():
    # Perfect 12-month seasonality: seasonal naive has zero backtest error.
    season = [10, 20, 30, 40, 50, 60, 70, 80, 90, 100, 110, 120]
    result = forecast_baseline(series(season * 2), 3)
    assert result["method"] == "seasonal_naive"
    assert [p["point_forecast"] for p in result["projections"]] == [10, 20, 30]
    assert all(p["interval_low"] == p["point_forecast"] for p in result["projections"])


def test_moving_average_released_when_it_beats_seasonal_naive():
    flat = [100] * 12 + [200] * 12  # level shift: last-year values are stale
    result = forecast_baseline(series(flat), 2)
    assert result["method"] == "moving_average_3"
    assert [p["point_forecast"] for p in result["projections"]] == [200, 200]


def test_missing_months_are_unknown_not_zero():
    values = [5] * 12 + [6] * 12
    values[12] = None  # the month a 1-step seasonal forecast would need is m12, not m00
    values[0] = None
    with pytest.raises(InsufficientHistory):
        forecast_baseline(series(values), 1)


def test_reproducible_and_horizon_bounds():
    values = list(range(1, 25))
    assert forecast_baseline(series(values), 3) == forecast_baseline(series(values), 3)
    for bad in (0, 4):
        with pytest.raises(ValueError):
            forecast_baseline(series(values), bad)
