"""Staged reason display for churn scores (reason_taxonomy.md A5-A8).

Pure and offline. Input is the output of ``churn_reasons.explain``; it only
re-groups real log-odds contributions of observed features. Nothing is invented:
imputed features never appear, weak or per-window items are always marked, and
fewer than three reasons is reported as ``reasons_below_minimum`` rather than
padded. Concept grouping and the 0.05 floor are development conventions pending
mentor acceptance; this is not an approved taxonomy.
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Mapping
from typing import Any

TAXONOMY_VERSION = "christ-reason-taxonomy-1.5-draft"
DISPLAY_VERSION = "moses-reason-display-dev-1.0"
STRONG_FLOOR = 0.05
MIN_REASONS = 3
WEAK_NOTE = "Pengaruhnya kecil terhadap skor."
DETAIL_NOTE = "Ini rincian jendela waktu dari alasan di atas."

CONCEPT_ORDER = ("RECENCY", "FREQUENCY", "SPEND", "TENURE")
FEATURE_CONCEPT = {
    "recency_days": "RECENCY",
    "purchase_count_60d": "FREQUENCY",
    "purchase_count_90d": "FREQUENCY",
    "purchase_count_365d": "FREQUENCY",
    "retained_revenue_90d": "SPEND",
    "retained_revenue_365d": "SPEND",
    "tenure_days": "TENURE",
}
# Fixed tie-break order for features (matches the model feature order).
FEATURE_ORDER = tuple(FEATURE_CONCEPT)
FEATURE_WINDOW = {
    "purchase_count_60d": ("Frekuensi pembelian", 60),
    "purchase_count_90d": ("Frekuensi pembelian", 90),
    "purchase_count_365d": ("Frekuensi pembelian", 365),
    "retained_revenue_90d": ("Pendapatan yang dipertahankan", 90),
    "retained_revenue_365d": ("Pendapatan yang dipertahankan", 365),
}
WINDOW_CODES = {
    "purchase_count_60d": "PURCHASE_FREQUENCY_60D",
    "purchase_count_90d": "PURCHASE_FREQUENCY_90D",
    "purchase_count_365d": "PURCHASE_FREQUENCY_365D",
    "retained_revenue_90d": "RETAINED_REVENUE_90D",
    "retained_revenue_365d": "RETAINED_REVENUE_365D",
}
CONCEPT_TEXT = {
    "RECENCY": "Jarak waktu sejak aktivitas terakhir ikut {verb} skor risiko churn.",
    "FREQUENCY": (
        "Frekuensi pembelian dalam beberapa jendela waktu ikut {verb} skor risiko churn."
    ),
    "SPEND": "Pendapatan yang dipertahankan dari pelanggan ini ikut {verb} skor risiko churn.",
    "TENURE": "Lama pelanggan tercatat ikut {verb} skor risiko churn.",
}
INCREASES, DECREASES = "INCREASES_RISK", "DECREASES_RISK"
_VERB = {INCREASES: "menaikkan", DECREASES: "menurunkan"}


def _finite(value: Any) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError("log_odds_contribution must be a finite number")
    number = float(value)
    if not math.isfinite(number):
        raise ValueError("log_odds_contribution must be a finite number")
    return number


def _observed(explained: Mapping[str, Any]) -> dict[str, float]:
    """Observed (non-imputed) signed contribution per known feature."""
    if not isinstance(explained, Mapping):
        raise ValueError("explained must be a mapping from churn_reasons.explain")
    observed: dict[str, float] = {}
    for key in ("reasons", "excluded_below_threshold"):
        items = explained.get(key)
        if not isinstance(items, list):
            raise ValueError(f"explained[{key!r}] must be a list")
        for item in items:
            feature = item.get("feature") if isinstance(item, Mapping) else None
            if feature not in FEATURE_CONCEPT:
                raise ValueError(f"Unmapped feature: {feature!r}")
            # `reasons` items carry missing=False; below-threshold items omit it.
            if item.get("missing", False) is not False:
                raise ValueError("An observed reason cannot be marked missing")
            if feature in observed:
                raise ValueError(f"Duplicate feature: {feature}")
            observed[feature] = _finite(item.get("log_odds_contribution"))
    return observed


def _direction(value: float) -> str:
    return INCREASES if value > 0 else DECREASES


def _context(factors: Iterable[Mapping[str, Any]]) -> list[dict[str, Any]]:
    if isinstance(factors, (str, bytes, Mapping)) or not isinstance(
        factors, (list, tuple)
    ):
        raise ValueError("context_factors must be a list of business-rule factors")
    result = []
    for factor in factors:
        if (
            not isinstance(factor, Mapping)
            or factor.get("source") != "BUSINESS_RULE"
            or not isinstance(factor.get("code"), str)
            or not isinstance(factor.get("text"), str)
            or not factor["code"].strip()
            or not factor["text"].strip()
        ):
            raise ValueError("Every context factor needs code, text and BUSINESS_RULE")
        result.append(
            {
                "code": factor["code"],
                "text": factor["text"],
                "direction": None,
                "source": "BUSINESS_RULE",
                "fill_stage": "CONTEXT",
            }
        )
    return result


def _concept_reason(concept: str, total: float, stage: str) -> dict[str, Any]:
    direction = _direction(total)
    text = CONCEPT_TEXT[concept].format(verb=_VERB[direction])
    if stage == "WEAK":
        text = f"{text} {WEAK_NOTE}"
    return {
        "code": concept,
        "text": text,
        "direction": direction,
        "source": "MODEL",
        "fill_stage": stage,
    }


def _detail_reason(feature: str, value: float) -> dict[str, Any]:
    label, days = FEATURE_WINDOW[feature]
    direction = _direction(value)
    text = (
        f"{label} dalam {days} hari terakhir ikut {_VERB[direction]} "
        f"skor risiko churn. {DETAIL_NOTE}"
    )
    if abs(value) < STRONG_FLOOR:
        text = f"{text} {WEAK_NOTE}"
    return {
        "code": WINDOW_CODES[feature],
        "text": text,
        "direction": direction,
        "source": "MODEL",
        "fill_stage": "DETAIL",
    }


def build_reason_display(
    explained: Mapping[str, Any],
    *,
    context_factors: Iterable[Mapping[str, Any]] = (),
) -> dict[str, Any]:
    """Keep strong reasons; only if fewer than three, add real marked ones."""
    observed = _observed(explained)
    context = _context(context_factors)

    totals: dict[str, float] = {}
    for feature, value in observed.items():
        concept = FEATURE_CONCEPT[feature]
        totals[concept] = totals.get(concept, 0.0) + value

    def ranked(concepts: Iterable[str]) -> list[str]:
        return sorted(concepts, key=lambda c: (-abs(totals[c]), CONCEPT_ORDER.index(c)))

    strong = ranked(c for c, t in totals.items() if abs(t) >= STRONG_FLOOR)
    weak = ranked(c for c, t in totals.items() if 0 < abs(t) < STRONG_FLOOR)

    reasons = [_concept_reason(c, totals[c], "STRONG") for c in strong] + context
    for concept in weak:
        if len(reasons) >= MIN_REASONS:
            break
        reasons.append(_concept_reason(concept, totals[concept], "WEAK"))

    if len(reasons) < MIN_REASONS:
        shown = {item["code"] for item in reasons if item["source"] == "MODEL"}
        details = sorted(
            (
                feature
                for feature, value in observed.items()
                if feature in FEATURE_WINDOW
                and value != 0
                and FEATURE_CONCEPT[feature] in shown
            ),
            key=lambda f: (-abs(observed[f]), FEATURE_ORDER.index(f)),
        )
        for feature in details:
            if len(reasons) >= MIN_REASONS:
                break
            reasons.append(_detail_reason(feature, observed[feature]))

    below = len(reasons) < MIN_REASONS
    if not below:
        note = None
    elif not reasons:
        note = "Alasan skor belum dapat dijelaskan dari data yang tersedia."
    else:
        note = (
            f"Hanya {len(reasons)} alasan yang dapat dijelaskan dari data "
            "yang tersedia."
        )
    return {
        "taxonomy_version": TAXONOMY_VERSION,
        "display_version": DISPLAY_VERSION,
        "reasons": reasons,
        "reasons_below_minimum": below,
        "below_minimum_text": note,
        "strong_floor": STRONG_FLOOR,
        "strong_floor_is_approved": False,
    }


def measure_reason_coverage(
    explanations: Iterable[Mapping[str, Any]],
) -> dict[str, Any]:
    """Count real outcomes of the staged rule; never claims FRD compliance."""
    total = strong_three = reached_three = 0
    by_count: dict[int, int] = {}
    for explained in explanations:
        result = build_reason_display(explained)
        strong_count = sum(item["fill_stage"] == "STRONG" for item in result["reasons"])
        count = len(result["reasons"])
        total += 1
        strong_three += strong_count >= MIN_REASONS
        reached_three += count >= MIN_REASONS
        by_count[count] = by_count.get(count, 0) + 1
    return {
        "taxonomy_version": TAXONOMY_VERSION,
        "display_version": DISPLAY_VERSION,
        "total": total,
        "strong_only_at_least_three": strong_three,
        "at_least_three_after_staged_filling": reached_three,
        "below_minimum": total - reached_three,
        "by_reason_count": dict(sorted(by_count.items())),
        "context_factors_included": False,
        "frd_compliance_claimed": False,
    }
