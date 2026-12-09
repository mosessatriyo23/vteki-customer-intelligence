"""FRD CLV arithmetic probes; factors here are test inputs, not business policy."""

import csv
from collections import defaultdict
from datetime import datetime, timezone
from io import TextIOWrapper
from pathlib import Path
from zipfile import ZipFile

import pytest

from services.data.models.frd_clv import CLVMethod, calculate_frd_clv

NOW = datetime(2026, 12, 8, tzinfo=timezone.utc)


def method(factors=None, authorized=False, cap=10_000_000):
    return CLVMethod("frd-clv-method-test-1", cap, factors, authorized)


def calc(revenues, *, months=12, band=None, config=None):
    return calculate_frd_clv(
        customer_id="generator-fixture-customer",
        actual_revenues=revenues,
        observation_months=months,
        churn_band=band,
        churn_model_version="test-churn-v1" if band else None,
        method=config or method(),
        computed_at=NOW,
    )


def test_generator_observed_actual_revenues_do_not_imply_a_forward_value():
    # Read only the existing own-generator package, without extraction or output.
    archive = (
        Path(__file__).resolve().parents[2]
        / "fixtures/demo_packages/SINTETIS-demo100-20261203.zip"
    )
    by_customer = defaultdict(list)
    window_start = datetime.fromisoformat("2025-12-08T00:00:00+00:00")
    with ZipFile(archive) as package:
        with package.open("package/transactions.csv") as member:
            for row in csv.DictReader(TextIOWrapper(member, encoding="utf-8")):
                occurred_at = datetime.fromisoformat(row["transaction_datetime"])
                if row["status"] == "COMPLETED" and window_start <= occurred_at < NOW:
                    by_customer[row["source_customer_ref"]].append(
                        int(row["actual_revenue"])
                    )
    # Customer selection remains local; no IDs or contacts enter test output.
    revenues = next(values for values in by_customer.values() if len(values) >= 2)
    assert all(value >= 0 for value in revenues)
    assert 0 < sum(revenues) < 10_000_000
    result = calc(revenues)
    assert result["historical_value"] == sum(revenues)
    assert result["forward_value"] is None
    assert result["value_tier"] is None
    assert result["status"] == "FORWARD_UNAVAILABLE"
    assert result["reason"] == "RETENTION_NOT_AUTHORIZED"
    assert result["method_approved"] is False
    assert result["value_horizon_months"] == 12
    assert result["revenue_not_profit"] is True
    assert result["capped_flag"] is False
    assert result["computed_at"] == NOW
    assert result["customer_id"] == "generator-fixture-customer"
    assert result["method_version"] == "frd-clv-method-test-1"


def test_authorized_band_factor_annualizes_observed_frequency_not_forward_window():
    result = calc(
        [100_000, 100_000], months=6, band="HIGH", config=method({"HIGH": 0.5}, True)
    )
    # 2 purchases / 6 months * 12 months * 100k average * 0.5
    assert result["historical_value"] == 200_000
    assert result["forward_value"] == 200_000
    assert result["value_tier"] == "SILVER"
    assert result["status"] == "PROJECTION_CALCULATED_NOT_APPROVED"
    assert result["churn_model_version"] == "test-churn-v1"
    assert result["method_approved"] is False


@pytest.mark.parametrize(
    ("amount", "tier"),
    [
        (199_999, "BRONZE"),
        (200_000, "SILVER"),
        (500_000, "GOLD"),
        (1_000_000, "PLATINUM"),
    ],
)
def test_minggu7_tier_boundaries_with_sufficient_history(amount, tier):
    result = calc(
        [amount / 2, amount / 2], band="HIGH", config=method({"HIGH": 0}, True)
    )
    assert result["value_tier"] == tier


def test_insufficient_history_is_not_misclassified_as_bronze():
    result = calc([1_000_000])
    assert result["value_tier"] == "INSUFFICIENT_HISTORY"
    assert result["forward_value"] is None
    assert result["status"] == "INSUFFICIENT_HISTORY"


def test_unrecognized_band_does_not_fall_back_to_a_factor():
    result = calc([100_000, 100_000], band="OTHER", config=method({"HIGH": 0.5}, True))
    assert result["forward_value"] is None
    assert result["value_tier"] is None
    assert result["reason"] == "RETENTION_BAND_UNAVAILABLE"


def test_unapproved_method_cannot_project_even_with_supplied_factors():
    result = calc([100_000, 100_000], band="HIGH", config=method({"HIGH": 0.5}))
    assert result["forward_value"] is None
    assert result["value_tier"] is None


def test_negative_and_excessive_values_are_capped_and_flagged():
    negative = calc([-10, 100], band="HIGH", config=method({"HIGH": 0}, True))
    assert negative["historical_value"] == 100
    assert negative["capped_flag"] is True
    huge = calc(
        [600_000, 600_000], band="HIGH", config=method({"HIGH": 1}, True, cap=1_500_000)
    )
    assert huge["historical_value"] == 1_200_000
    assert huge["forward_value"] == 1_200_000
    assert huge["capped_flag"] is False


@pytest.mark.parametrize(
    "revenues,months,retention,expected_forward,flag",
    [
        ([750_000, 750_000], 12, 1, 1_500_000, False),
        ([1_000_000, 1_000_000], 12, 1, 1_500_000, True),
        ([1_000_000, 1_000_000], 12, 0.5, 1_000_000, True),
        ([2_000_000, 0], 24, 0.5, 500_000, True),
    ],
)
def test_independent_caps_preserve_uncapped_observed_rate(
    revenues, months, retention, expected_forward, flag
):
    result = calc(
        revenues,
        months=months,
        band="HIGH",
        config=method({"HIGH": retention}, True, cap=1_500_000),
    )
    assert result["historical_value"] == 1_500_000
    assert result["forward_value"] == expected_forward
    assert result["capped_flag"] is flag
    assert result["observation_months"] == months


def test_tier_uses_unrounded_combined_components_without_shared_cap():
    result = calc(
        [50_000, 50_000], band="HIGH", config=method({"HIGH": 1}, True, cap=100_000)
    )
    assert result["historical_value"] == result["forward_value"] == 100_000
    assert result["value_tier"] == "SILVER"
    assert result["capped_flag"] is False


@pytest.mark.parametrize("bad", [True, "200", None, float("nan"), float("inf")])
def test_invalid_revenue_fails_closed(bad):
    with pytest.raises(ValueError):
        calc([bad, 100])


@pytest.mark.parametrize("bad", [True, 0, -1, float("inf")])
def test_invalid_observation_window_fails_closed(bad):
    with pytest.raises(ValueError):
        calc([100, 100], months=bad)


def test_invalid_factor_and_cap_fail_even_when_projection_blocked():
    with pytest.raises(ValueError):
        calc([100, 100], config=method({"HIGH": 1.1}))
    with pytest.raises(ValueError):
        calc([100, 100], config=method(cap=float("nan")))


def test_projection_requires_churn_model_version():
    with pytest.raises(ValueError):
        calculate_frd_clv(
            customer_id="fixture",
            actual_revenues=[100, 100],
            observation_months=12,
            churn_band="HIGH",
            churn_model_version=None,
            method=method({"HIGH": 0.5}, True),
            computed_at=NOW,
        )
