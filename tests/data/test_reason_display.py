"""Staged reason filling (reason_taxonomy.md A5/A7) adds real attributions only."""

import pytest

from services.data.models.reason_display import (
    DETAIL_NOTE,
    STRONG_FLOOR,
    TAXONOMY_VERSION,
    WEAK_NOTE,
    build_reason_display,
    measure_reason_coverage,
)

CONTEXT_MEMBERSHIP = {
    "code": "MEMBERSHIP_EXPIRING",
    "text": "Masa keanggotaan akan berakhir dalam 15 hari atau kurang.",
    "source": "BUSINESS_RULE",
}


def feature(name, contribution, *, missing=False):
    return {
        "feature": name,
        "log_odds_contribution": contribution,
        "missing": missing,
        "feature_value": None if missing else 1.0,
        "imputed_value": 1.0,
    }


def explained(strong=(), weak=(), imputed=()):
    """Shape of services.data.models.churn_reasons.explain output."""
    return {
        "reasons": [
            {**feature(name, value), "code": "X", "direction": "INCREASES_RISK"}
            for name, value in strong
        ],
        # Real churn_reasons output: below-threshold items carry no `missing` key.
        "excluded_below_threshold": [
            {
                "feature": name,
                "reason": "absolute contribution below the development floor",
                "log_odds_contribution": value,
            }
            for name, value in weak
        ],
        "excluded_imputed": [
            feature(name, value, missing=True) for name, value in imputed
        ],
    }


def codes(result):
    return [item["code"] for item in result["reasons"]]


def test_three_strong_concepts_are_kept_without_any_filler():
    result = build_reason_display(
        explained(
            strong=(
                ("recency_days", 0.9),
                ("purchase_count_90d", -0.4),
                ("retained_revenue_90d", 0.2),
                ("tenure_days", 0.1),
            )
        )
    )

    assert codes(result) == ["RECENCY", "FREQUENCY", "SPEND", "TENURE"]
    assert result["reasons_below_minimum"] is False
    assert all(item["fill_stage"] == "STRONG" for item in result["reasons"])
    assert all(WEAK_NOTE not in item["text"] for item in result["reasons"])
    assert result["taxonomy_version"] == TAXONOMY_VERSION


def test_frequency_windows_collapse_into_one_concept_summed_by_direction():
    result = build_reason_display(
        explained(
            strong=(
                ("purchase_count_60d", 0.30),
                ("purchase_count_90d", 0.25),
                ("purchase_count_365d", -0.10),
                ("recency_days", 0.40),
            )
        )
    )

    # Two strong concepts; the third slot is the largest real frequency window.
    assert codes(result) == ["FREQUENCY", "RECENCY", "PURCHASE_FREQUENCY_60D"]
    frequency = result["reasons"][0]
    assert frequency["direction"] == "INCREASES_RISK"
    assert frequency["text"].endswith("menaikkan skor risiko churn.")
    assert result["reasons_below_minimum"] is False


def test_decreasing_risk_concept_counts_as_a_reason():
    result = build_reason_display(
        explained(
            strong=(
                ("recency_days", -0.9),
                ("purchase_count_90d", -0.4),
                ("tenure_days", -0.2),
            )
        )
    )

    assert codes(result) == ["RECENCY", "FREQUENCY", "TENURE"]
    assert all(item["direction"] == "DECREASES_RISK" for item in result["reasons"])
    assert all(
        "menurunkan skor risiko churn." in item["text"] for item in result["reasons"]
    )


def test_context_factors_count_towards_the_minimum_and_are_labelled():
    result = build_reason_display(
        explained(strong=(("recency_days", 0.9), ("tenure_days", 0.2))),
        context_factors=[CONTEXT_MEMBERSHIP],
    )

    assert codes(result) == ["RECENCY", "TENURE", "MEMBERSHIP_EXPIRING"]
    assert result["reasons"][2]["source"] == "BUSINESS_RULE"
    assert result["reasons"][2]["fill_stage"] == "CONTEXT"
    assert result["reasons_below_minimum"] is False
    assert all(item["source"] == "MODEL" for item in result["reasons"][:2])


def test_weak_concepts_fill_up_to_three_and_are_marked():
    result = build_reason_display(
        explained(
            strong=(("recency_days", 0.9),),
            weak=(("purchase_count_90d", 0.04), ("tenure_days", -0.01)),
        )
    )

    assert codes(result) == ["RECENCY", "FREQUENCY", "TENURE"]
    assert [item["fill_stage"] for item in result["reasons"]] == [
        "STRONG",
        "WEAK",
        "WEAK",
    ]
    assert result["reasons"][1]["text"].endswith(WEAK_NOTE)
    assert result["reasons"][2]["text"].endswith(WEAK_NOTE)
    assert result["reasons_below_minimum"] is False


def test_filling_stops_exactly_at_three():
    result = build_reason_display(
        explained(
            strong=(("recency_days", 0.9), ("tenure_days", 0.1)),
            weak=(("purchase_count_90d", 0.04), ("retained_revenue_90d", 0.03)),
        )
    )

    assert codes(result) == ["RECENCY", "TENURE", "FREQUENCY"]
    assert len(result["reasons"]) == 3


def test_window_details_are_the_last_resort_and_name_their_window():
    result = build_reason_display(
        explained(
            strong=(
                ("purchase_count_60d", 0.30),
                ("purchase_count_90d", 0.25),
            )
        )
    )

    assert codes(result) == [
        "FREQUENCY",
        "PURCHASE_FREQUENCY_60D",
        "PURCHASE_FREQUENCY_90D",
    ]
    details = result["reasons"][1:]
    assert all(item["fill_stage"] == "DETAIL" for item in details)
    assert all(item["text"].endswith(DETAIL_NOTE) for item in details)
    assert "60 hari terakhir" in details[0]["text"]
    assert "90 hari terakhir" in details[1]["text"]
    assert result["reasons_below_minimum"] is False


def test_small_window_detail_keeps_both_the_detail_and_weak_marks():
    result = build_reason_display(
        explained(
            strong=(("recency_days", 0.9),),
            weak=(("purchase_count_60d", 0.04), ("purchase_count_90d", 0.01)),
        )
    )

    # FREQUENCY sums to 0.05, so it is strong; its windows are individually weak.
    assert codes(result) == ["RECENCY", "FREQUENCY", "PURCHASE_FREQUENCY_60D"]
    detail = result["reasons"][2]
    assert detail["fill_stage"] == "DETAIL"
    assert DETAIL_NOTE in detail["text"]
    assert detail["text"].endswith(WEAK_NOTE)


def test_single_feature_concepts_have_no_window_detail_to_borrow():
    result = build_reason_display(explained(strong=(("recency_days", 0.9),)))

    assert codes(result) == ["RECENCY"]
    assert result["reasons_below_minimum"] is True
    assert result["below_minimum_text"] == (
        "Hanya 1 alasan yang dapat dijelaskan dari data yang tersedia."
    )


def test_imputed_features_never_become_reasons_or_details():
    result = build_reason_display(
        explained(
            strong=(("recency_days", 0.9),),
            imputed=(("purchase_count_90d", 2.0), ("tenure_days", 2.0)),
        )
    )

    assert codes(result) == ["RECENCY"]
    assert result["reasons_below_minimum"] is True


def test_no_observed_contribution_yields_the_explicit_empty_sentence():
    result = build_reason_display(explained(imputed=(("recency_days", 1.0),)))

    assert result["reasons"] == []
    assert result["reasons_below_minimum"] is True
    assert result["below_minimum_text"] == (
        "Alasan skor belum dapat dijelaskan dari data yang tersedia."
    )


def test_zero_contribution_is_not_an_influence():
    result = build_reason_display(
        explained(strong=(("recency_days", 0.9),), weak=(("tenure_days", 0.0),))
    )

    assert codes(result) == ["RECENCY"]


def test_concept_whose_windows_cancel_out_is_not_presented_as_strong():
    result = build_reason_display(
        explained(
            strong=(("purchase_count_60d", 0.30), ("purchase_count_90d", -0.30)),
            weak=(("recency_days", 0.04),),
        )
    )

    # Net frequency influence is zero, so the concept is not shown, and details
    # may only elaborate a concept that is shown (A7 step 2.2).
    assert codes(result) == ["RECENCY"]
    assert result["reasons"][0]["fill_stage"] == "WEAK"
    assert result["reasons_below_minimum"] is True


def test_strong_floor_boundary_is_inclusive():
    strong = build_reason_display(explained(strong=(("recency_days", STRONG_FLOOR),)))
    weak = build_reason_display(
        explained(weak=(("recency_days", STRONG_FLOOR - 1e-9),))
    )

    assert strong["reasons"][0]["fill_stage"] == "STRONG"
    assert weak["reasons"][0]["fill_stage"] == "WEAK"


@pytest.mark.parametrize(
    "factors", [None, "MEMBERSHIP_EXPIRING", [{"code": "X", "text": "t"}], [{}]]
)
def test_unknown_or_malformed_context_factors_are_rejected(factors):
    with pytest.raises(ValueError):
        build_reason_display(
            explained(strong=(("recency_days", 0.9),)), context_factors=factors
        )


def test_measurement_reports_real_counts_without_claiming_compliance():
    coverage = measure_reason_coverage(
        [
            explained(strong=(("recency_days", 0.9), ("tenure_days", 0.2))),
            explained(
                strong=(("recency_days", 0.9),),
                weak=(("tenure_days", 0.01), ("purchase_count_90d", 0.01)),
            ),
            explained(imputed=(("recency_days", 1.0),)),
        ]
    )

    assert coverage["total"] == 3
    assert coverage["strong_only_at_least_three"] == 0
    assert coverage["at_least_three_after_staged_filling"] == 1
    assert coverage["below_minimum"] == 2
    assert coverage["by_reason_count"] == {0: 1, 2: 1, 3: 1}
    assert coverage["taxonomy_version"] == TAXONOMY_VERSION
    assert coverage["frd_compliance_claimed"] is False
