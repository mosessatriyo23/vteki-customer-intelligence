"""Synthetic categories/cycles below are test constants, not approved business data."""

from datetime import date, datetime, timedelta, timezone, tzinfo

import pytest

from services.data.replenishment import calculate_replenishment
from services.decision.nba.engine import EligibilityProfile

UTC = timezone.utc
EXECUTION = datetime(2024, 3, 1, tzinfo=UTC)


def calculate(purchase=EXECUTION, cycle=7, execution=EXECUTION, category="TEST_ONLY"):
    return calculate_replenishment(
        category=category,
        last_qualifying_purchases={"TEST_ONLY": purchase},
        usage_cycles={"TEST_ONLY": cycle},
        execution_at=execution,
    )


def test_wib_midnight_uses_calendar_dates_not_elapsed_days():
    result = calculate(
        purchase=datetime(2024, 2, 28, 16, 59, tzinfo=UTC),
        execution=datetime(2024, 2, 28, 17, 0, tzinfo=UTC),
        cycle=2,
    )
    assert result.category == "TEST_ONLY"
    assert result.last_purchase_date_wib == date(2024, 2, 28)
    assert result.cycle_days == 2
    assert result.due_date_wib == date(2024, 3, 1)
    assert result.days_until_replenishment == 1


@pytest.mark.parametrize("execution_day, expected", [(2, 0), (4, -2)])
def test_due_today_and_overdue(execution_day, expected):
    result = calculate(
        purchase=datetime(2024, 3, 1, tzinfo=UTC),
        execution=datetime(2024, 3, execution_day, tzinfo=UTC),
        cycle=1,
    )
    assert result.days_until_replenishment == expected


def test_leap_day_and_non_wib_timezone():
    result = calculate(
        purchase=datetime(2024, 2, 28, 23, tzinfo=timezone(timedelta(hours=-5))),
        execution=EXECUTION,
        cycle=1,
    )
    assert result.last_purchase_date_wib == date(2024, 2, 29)
    assert result.due_date_wib == date(2024, 3, 1)
    assert result.days_until_replenishment == 0


@pytest.mark.parametrize(
    "purchase, cycle", [(None, 7), (EXECUTION, None), (None, None)]
)
def test_missing_input_is_none_not_zero(purchase, cycle):
    result = calculate(purchase=purchase, cycle=cycle)
    assert result.due_date_wib is None
    assert result.days_until_replenishment is None


@pytest.mark.parametrize("category", ["test_only", " TEST_ONLY", "UNKNOWN"])
def test_exact_category_lookup_no_normalization_or_fallback(category):
    result = calculate(category=category)
    assert result.last_purchase_date_wib is None
    assert result.cycle_days is None
    assert result.days_until_replenishment is None


@pytest.mark.parametrize("cycle", [0, -1, True, False, 1.5, "7"])
def test_invalid_cycles_rejected_even_without_purchase(cycle):
    with pytest.raises(ValueError, match="cycle"):
        calculate(cycle=cycle, purchase=None)


class NoOffset(tzinfo):
    def utcoffset(self, dt):
        return None


@pytest.mark.parametrize(
    "invalid",
    [
        "2024-03-01",
        date(2024, 3, 1),
        datetime(2024, 3, 1),
        datetime(2024, 3, 1, tzinfo=NoOffset()),
    ],
)
def test_reject_invalid_purchase_and_execution(invalid):
    with pytest.raises(ValueError, match="datetime"):
        calculate(purchase=invalid)
    with pytest.raises(ValueError, match="datetime"):
        calculate(execution=invalid)


def test_future_purchase_rejected_even_on_same_wib_date_and_missing_cycle():
    with pytest.raises(ValueError, match="future"):
        calculate(purchase=EXECUTION + timedelta(seconds=1), cycle=None)


@pytest.mark.parametrize("category", [None, "", "  ", 1])
def test_invalid_category(category):
    with pytest.raises(ValueError, match="category"):
        calculate(category=category)


@pytest.mark.parametrize("field", ["last_qualifying_purchases", "usage_cycles"])
@pytest.mark.parametrize("invalid", [None, [], {1: None}, {"": None}])
def test_invalid_mappings(field, invalid):
    arguments = dict(
        category="TEST_ONLY",
        last_qualifying_purchases={},
        usage_cycles={},
        execution_at=EXECUTION,
    )
    arguments[field] = invalid
    with pytest.raises(ValueError):
        calculate_replenishment(**arguments)


def test_results_are_independent_per_category_and_fit_existing_profile_field():
    arguments = dict(
        last_qualifying_purchases={"A": EXECUTION, "B": EXECUTION},
        usage_cycles={"A": 2, "B": 9},
        execution_at=EXECUTION,
    )
    a = calculate_replenishment(category="A", **arguments)
    b = calculate_replenishment(category="B", **arguments)
    assert (a.days_until_replenishment, b.days_until_replenishment) == (2, 9)
    profile = EligibilityProfile(
        customer_id="synthetic",
        tenure_days=1,
        membership_days_remaining=0,
        has_active_membership=False,
        days_until_replenishment=a.days_until_replenishment,
    )
    assert profile.days_until_replenishment == 2
    profile.days_until_replenishment = calculate(purchase=None).days_until_replenishment
    assert profile.days_until_replenishment is None
