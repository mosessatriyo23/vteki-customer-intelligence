"""Pure per-category arithmetic; no source qualification or eligibility decisions."""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone

_WIB = timezone(timedelta(hours=7))


@dataclass(frozen=True)
class ReplenishmentResult:
    category: str
    last_purchase_date_wib: date | None
    cycle_days: int | None
    due_date_wib: date | None
    days_until_replenishment: int | None


def _validate_category(category: object) -> None:
    if not isinstance(category, str) or not category.strip():
        raise ValueError("category must be a nonempty string")


def _validate_datetime(value: object) -> datetime:
    if (
        not isinstance(value, datetime)
        or value.tzinfo is None
        or value.utcoffset() is None
    ):
        raise ValueError("expected a timezone-aware datetime with a UTC offset")
    return value


def calculate_replenishment(
    *,
    category: str,
    last_qualifying_purchases: Mapping[str, datetime | None],
    usage_cycles: Mapping[str, int | None],
    execution_at: datetime,
) -> ReplenishmentResult:
    """Calculate one category using exact keys and WIB calendar-date subtraction.

    Caller supplies a verified last qualifying purchase per category and an explicit
    usage-cycle lookup, not repeat-purchase gaps. Caller owns transaction identity,
    category qualification, refund lineage and historical completeness. Only the
    selected category's values are consumed; no cross-category policy is applied.
    Missing key/None is unknown, never zero. No I/O or current-clock lookup occurs.
    """
    _validate_category(category)
    execution = _validate_datetime(execution_at)
    for lookup in (last_qualifying_purchases, usage_cycles):
        if not isinstance(lookup, Mapping):
            raise ValueError("category lookup must be a mapping")
        for key in lookup:
            _validate_category(key)

    cycle = usage_cycles.get(category)
    if cycle is not None and (type(cycle) is not int or cycle <= 0):
        raise ValueError("usage cycle must be a positive integer or None")

    purchase = last_qualifying_purchases.get(category)
    purchase_date = None
    if purchase is not None:
        purchase = _validate_datetime(purchase)
        if purchase.astimezone(timezone.utc) > execution.astimezone(timezone.utc):
            raise ValueError("last qualifying purchase must not be in the future")
        purchase_date = purchase.astimezone(_WIB).date()

    due_date = None
    days_until = None
    if purchase_date is not None and cycle is not None:
        try:
            due_date = purchase_date + timedelta(days=cycle)
        except OverflowError as exc:
            raise ValueError(
                "usage cycle produces an unrepresentable due date"
            ) from exc
        days_until = (due_date - execution.astimezone(_WIB).date()).days

    return ReplenishmentResult(
        category=category,
        last_purchase_date_wib=purchase_date,
        cycle_days=cycle,
        due_date_wib=due_date,
        days_until_replenishment=days_until,
    )
