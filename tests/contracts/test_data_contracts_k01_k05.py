"""K-01, K-03, K-04, K-05 schemas describe what the code actually produces."""

import json
from pathlib import Path

import jsonschema
import pytest

from services.data.features.registry import FeatureRegistry
from services.data.models import prediction_contract as pc
from services.data.segmentation.snapshot import FIELDS, RULE_VERSION

CONTRACTS = Path(__file__).resolve().parents[2] / "contracts"
GOLDEN = "123e4567-e89b-42d3-a456-426614174000"


def schema(name: str) -> dict:
    loaded = json.loads((CONTRACTS / name).read_text(encoding="utf-8"))
    jsonschema.Draft7Validator.check_schema(loaded)
    return loaded


def valid(name: str, instance: dict) -> list[str]:
    validator = jsonschema.Draft7Validator(
        schema(name), format_checker=jsonschema.FormatChecker()
    )
    return sorted(error.message for error in validator.iter_errors(instance))


# ---- K-01 -----------------------------------------------------------------
K01 = "K-01_golden_customer_id.json"


def golden(**override):
    row = {
        "golden_customer_id": GOLDEN,
        "status": "APPROVED",
        "first_source_batch_id": "batch-1",
        "anchor_source_id": "CUST-1",
        "merged_into_golden_id": None,
    }
    row.update(override)
    return row


def test_k01_accepts_every_status_the_database_allows():
    for status in ("PROVISIONAL", "REVIEW_REQUIRED", "APPROVED", "REJECTED"):
        assert valid(K01, golden(status=status)) == []


def test_k01_a_merged_identity_stays_approved_and_points_to_its_successor():
    # registry.py keeps status APPROVED and sets merged_into_golden_id on merge.
    merged = golden(status="APPROVED", merged_into_golden_id=GOLDEN[:-1] + "1")
    assert valid(K01, merged) == []


def test_k01_status_enum_matches_the_database_check_constraint():
    import re

    migration = (
        Path(__file__).resolve().parents[2]
        / "migrations/versions/0010_james_snapshot_controls.py"
    ).read_text(encoding="utf-8")
    allowed = set(
        re.search(r"status IN \('PROVISIONAL'[^)]*\)", migration)
        .group(0)
        .split("'")[1::2]
    )
    assert set(schema(K01)["properties"]["status"]["enum"]) == allowed


@pytest.mark.parametrize(
    "bad",
    [
        golden(golden_customer_id="CUST-1"),
        golden(golden_customer_id=GOLDEN.upper() + "x"),
        golden(status="DELETED"),
        golden(status="MERGED"),
        golden(merged_into_golden_id="CUST-2"),
        {k: v for k, v in golden().items() if k != "anchor_source_id"},
        golden(extra_field=1),
    ],
)
def test_k01_rejects_unsafe_identity_rows(bad):
    assert valid(K01, bad)


# ---- K-03 -----------------------------------------------------------------
K03 = "K-03_feature_definition.json"


def test_k03_accepts_a_real_registry_entry_in_every_state():
    registry = FeatureRegistry(set())
    entry = registry.register(
        feature_name="recency_days",
        feature_version="event-time-dev-1.0",
        description="Days since last purchase",
        source_fields=("transactions.occurred_at",),
        owner="moses",
    )
    for state in ("DRAFT", "ACTIVE", "DEPRECATED"):
        entry["state"] = state
        assert valid(K03, json.loads(json.dumps(entry))) == []


@pytest.mark.parametrize(
    "patch",
    [
        {"state": "RETIRED"},
        {"source_fields": []},
        {"feature_name": ""},
        {"owner": "  "},
        {"surprise": True},
    ],
)
def test_k03_rejects_malformed_definitions(patch):
    registry = FeatureRegistry(set())
    entry = json.loads(
        json.dumps(
            registry.register(
                feature_name="f",
                feature_version="v1",
                description="d",
                source_fields=("a",),
                owner="moses",
            )
        )
    )
    entry.update(patch)
    assert valid(K03, entry)


# ---- K-04 -----------------------------------------------------------------
K04 = "K-04_prediction_record.json"


def build_record(probability=0.42):
    prediction = {
        "golden_customer_id": GOLDEN,
        "cutoff_at": "2026-09-06T00:00:00+07:00",
        "churn_probability": probability,
        "model_version": "m-1",
        "feature_version": "f-1",
        "label_version": "l-1",
        "horizon_days": 90,
        "generated_at": "2026-09-06T12:00:00+07:00",
        "valid_until": None,
    }
    reasons = {
        "golden_customer_id": GOLDEN,
        "cutoff_at": "2026-09-06T00:00:00+07:00",
        "model_version": "m-1",
        "feature_version": "f-1",
        "label_version": "l-1",
        "reasons": [
            {
                "code": "PURCHASE_RECENCY",
                "direction": "INCREASES_RISK",
                "feature": "recency_days",
                "log_odds_contribution": 0.9,
                "feature_value": 10,
                "missing": False,
            }
        ],
        "excluded_below_threshold": [],
        "excluded_imputed": [],
        "status": "INSUFFICIENT_EXPLANATION",
    }
    return pc.build_record(
        prediction, reasons, generated_at="2026-09-06T12:00:00+07:00"
    )


def test_k04_accepts_the_real_producer_output():
    record = json.loads(json.dumps(build_record()))
    assert valid(K04, record) == []


@pytest.mark.parametrize("probability", [1.5, -0.2, float("nan")])
def test_k04_accepts_the_real_invalid_score_record_with_empty_score(probability):
    record = json.loads(json.dumps(build_record(probability), allow_nan=True))
    assert record["contract_status"] == "INVALID_SCORE"
    assert record["score"] is None and record["band"] is None
    assert valid(K04, record) == []


@pytest.mark.parametrize("patch", [{"score": None}, {"band": None}])
def test_k04_schema_partial_rows_must_carry_a_score_and_band(patch):
    record = json.loads(json.dumps(build_record()))
    assert record["contract_status"] == "SCHEMA_PARTIAL"
    record.update(patch)
    assert valid(K04, record)


def test_k04_documents_that_the_producer_has_no_prediction_id():
    record = json.loads(json.dumps(build_record()))
    assert "prediction_id" not in record
    assert record["contract_status"] in ("SCHEMA_PARTIAL", "INVALID_SCORE")
    assert record["serving_ready"] is False and record["approved"] is False


@pytest.mark.parametrize(
    "patch",
    [
        {"score": 1.2},
        {"score": -0.1},
        {"band": "EXTREME"},
        {"horizon_days": 30},
        {"prediction_type": "PROPENSITY"},
        {"contract_status": "OK"},
        {"serving_ready": True},
        {"approved": True},
        {"customer_id": "CUST-1"},
    ],
)
def test_k04_rejects_values_the_producer_must_never_emit(patch):
    record = json.loads(json.dumps(build_record()))
    record.update(patch)
    assert valid(K04, record)


def test_k04_enums_match_the_producer_constants():
    properties = schema(K04)["properties"]
    # None is allowed only so INVALID_SCORE rows can carry an empty band.
    assert properties["band"]["enum"] == [*pc.BANDS, None]
    assert properties["contract_status"]["enum"] == list(pc.STATUSES)
    assert properties["horizon_days"]["const"] == 90


# ---- K-05 -----------------------------------------------------------------
K05 = "K-05_segment_membership.json"


def snapshot(**override):
    row = {
        "golden_customer_id": GOLDEN,
        "cutoff_at": "2026-06-01T00:00:00+07:00",
        "identity_status": "APPROVED",
        "recency_days": 12,
        "frequency": 4,
        "monetary": 900000,
        "rfm_window_days": 365,
        "r_score": 5,
        "f_score": 4,
        "m_score": 4,
        "rfm_code": "544",
        "tenure_days": 400,
        "transactions_60d": 3,
        "transactions_90d": 4,
        "revenue_90d": 600000,
        "lifecycle": "ACTIVE",
        "rule_version": RULE_VERSION,
    }
    row.update(override)
    return row


def test_k05_covers_exactly_the_snapshot_fields():
    properties = set(schema(K05)["properties"])
    assert set(FIELDS) <= properties
    # Only contract metadata may be extra; no invented business fields.
    assert properties - set(FIELDS) == {"contract_version"}


@pytest.mark.parametrize(
    "stage",
    [
        "NEW",
        "ACTIVE",
        "LOYAL",
        "OCCASIONAL",
        "AT_RISK",
        "DORMANT",
        "CHURNED",
        "REACTIVATED",
        "NEVER_TRANSACTED",
        "UNCLASSIFIED",
    ],
)
def test_k05_accepts_every_stage_lifecycle_can_return(stage):
    assert valid(K05, snapshot(lifecycle=stage)) == []


def test_k05_allows_a_null_recency_only_for_new_or_never_transacted():
    # Observed in real build_segments output: a brand-new customer with no purchase.
    for stage in ("NEW", "NEVER_TRANSACTED"):
        assert valid(K05, snapshot(recency_days=None, lifecycle=stage)) == []
    assert valid(K05, snapshot(recency_days=None, lifecycle="ACTIVE"))


@pytest.mark.parametrize(
    "patch",
    [
        {"lifecycle": "VIP"},
        {"r_score": 6},
        {"f_score": 0},
        {"rfm_code": "54"},
        {"frequency": -1},
        {"identity_status": "DELETED"},
    ],
)
def test_k05_rejects_out_of_range_segments(patch):
    assert valid(K05, snapshot(**patch))


def test_k05_validates_real_build_segments_output():
    """Generated synthetic data must satisfy K-05 without hand-written rows."""
    import argparse
    import tempfile
    from datetime import date, datetime

    from generator.generate import run as generate
    from services.data.identity.cli import run as resolve
    from services.data.segmentation.snapshot import build_segments

    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        inbound, resolution = root / "inbound", root / "identity"
        generate(
            argparse.Namespace(
                seed=20260906,
                customers=40,
                as_of_date=date(2026, 9, 6),
                output_dir=inbound,
                ground_truth_dir=root / "truth",
            )
        )
        resolve(inbound / "crm_customers.csv", resolution, synthetic_aliases=True)
        rows = build_segments(
            inbound, resolution, datetime.fromisoformat("2026-06-01T00:00:00+07:00")
        )

    assert rows, "The generator must produce at least one segment row"
    validator = jsonschema.Draft7Validator(
        schema(K05), format_checker=jsonschema.FormatChecker()
    )
    for row in rows:
        payload = json.loads(json.dumps(row, default=str))
        assert sorted(validator.iter_errors(payload), key=str) == []
