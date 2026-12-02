"""Importer rejects unknown contract status and over-long values before the DB."""

import hashlib
import json

import pytest

from services.data.models.prediction_review import validate_prediction_import

CUSTOMER = "6b3ddba4-0825-4e58-a392-d183b71023d0"


def bundle(row_patch=None, manifest_patch=None, drop=()):
    versions = dict(
        model_version="model-v1", feature_set_version="fv1", label_version="lv1"
    )
    row = dict(
        **versions,
        customer_id=CUSTOMER,
        cutoff_at="2026-11-01T00:00:00+00:00",
        score=0.5,
        band="MEDIUM",
        contract_status="SCHEMA_PARTIAL",
        reason_codes=[],
        serving_ready=False,
        approved=False,
    )
    row.update(row_patch or {})
    for key in drop:
        row.pop(key)
    payload = (json.dumps(row, sort_keys=True) + "\n").encode()
    manifest = dict(
        **versions,
        prediction_type="CHURN",
        producer_version="test-producer",
        development_only=True,
        serving_ready=False,
        approved=False,
        prediction_id_produced=False,
        rows=1,
        output_sha256={"records.jsonl": hashlib.sha256(payload).hexdigest()},
    )
    manifest.update(manifest_patch or {})
    return manifest, [row]


@pytest.mark.parametrize("status", ["SCHEMA_PARTIAL", "INVALID_SCORE"])
def test_known_statuses_are_accepted(status):
    assert validate_prediction_import(*bundle({"contract_status": status}))


def test_missing_contract_status_is_rejected():
    with pytest.raises(ValueError, match="contract_status"):
        validate_prediction_import(*bundle(drop=("contract_status",)))


@pytest.mark.parametrize("status", ["unknown", "", None, "OK", 1, [], {}])
def test_unrecognized_contract_status_is_rejected(status):
    with pytest.raises(ValueError, match="contract_status"):
        validate_prediction_import(*bundle({"contract_status": status}))


def test_overlong_band_is_a_validation_error():
    with pytest.raises(ValueError, match="band"):
        validate_prediction_import(*bundle({"band": "X" * 33}))


@pytest.mark.parametrize(
    "patch, message",
    [
        ({"producer_version": "p" * 65}, "producer_version is too long"),
        ({"prediction_type": "t" * 65}, "prediction_type is too long"),
    ],
)
def test_overlong_manifest_values_are_validation_errors(patch, message):
    with pytest.raises(ValueError, match=message):
        validate_prediction_import(*bundle(manifest_patch=patch))
