import hashlib
import json
from pathlib import Path

import pytest

from scripts.build_churn_review_sample import build_review_sample


def _record(band: str, customer_id: str) -> dict:
    return {
        "approved": False,
        "band": band,
        "contract_status": "SCHEMA_PARTIAL",
        "customer_id": customer_id,
        "cutoff_at": "2026-09-06T00:00:00+07:00",
        "development_only": True,
        "feature_set_version": "event-time-dev-1.0",
        "label_version": "christ-churn90-three-events-dev-1.2",
        "meets_three_distinct_concepts": True,
        "model_version": "moses-fitted-churn-dev-1.0",
        "prediction_type": "CHURN",
        "producer_version": "prediction-contract-dev-v4",
        "reason_codes": [],
        "reason_count_ok": True,
        "score": 0.1 if band == "LOW" else 0.9,
        "score_is_calibrated": False,
        "serving_ready": False,
        "valid_until": None,
    }


def _source(tmp_path, *, per_band=3, tamper=False):
    records = [
        _record("LOW", f"0000000{index}-2e79-5a97-958f-4e96b76bf7e9")
        for index in range(per_band)
    ] + [
        _record("HIGH", f"1000000{index}-2e79-5a97-958f-4e96b76bf7e9")
        for index in range(per_band)
    ]
    data = b"".join(
        (json.dumps(row, sort_keys=True, allow_nan=False) + "\n").encode("utf-8")
        for row in records
    )
    source = tmp_path / "source"
    source.mkdir()
    (source / "records.jsonl").write_bytes(data + (b" " if tamper else b""))
    manifest = {
        "approved": False,
        "development_only": True,
        "feature_set_version": "event-time-dev-1.0",
        "label_version": "christ-churn90-three-events-dev-1.2",
        "model_version": "moses-fitted-churn-dev-1.0",
        "output_sha256": {"records.jsonl": hashlib.sha256(data).hexdigest()},
        "prediction_id_produced": False,
        "prediction_type": "CHURN",
        "producer_version": "prediction-contract-dev-v4",
        "rows": len(records),
        "serving_ready": False,
    }
    (source / "contract_manifest.json").write_text(json.dumps(manifest), "utf-8")
    return source


def test_samples_per_band_and_preserves_record_bytes(tmp_path):
    source = _source(tmp_path)
    result = build_review_sample(source, tmp_path / "out", per_band=2)

    sample_dir = tmp_path / "out"
    lines = (sample_dir / "records.jsonl").read_bytes().splitlines(keepends=True)
    source_lines = (source / "records.jsonl").read_bytes().splitlines(keepends=True)
    assert lines == [source_lines[0], source_lines[1], source_lines[3], source_lines[4]]
    assert result["rows"] == 4
    assert result["counts_by_band"] == {"HIGH": 2, "LOW": 2}


def test_sample_manifest_records_parent_provenance_and_own_hash(tmp_path):
    source = _source(tmp_path)
    build_review_sample(source, tmp_path / "out", per_band=2)

    sample = json.loads(
        (tmp_path / "out" / "contract_manifest.json").read_text("utf-8")
    )
    parent = json.loads((source / "contract_manifest.json").read_text("utf-8"))
    sample_bytes = (tmp_path / "out" / "records.jsonl").read_bytes()

    assert sample["rows"] == 4
    assert sample["output_sha256"] == {
        "records.jsonl": hashlib.sha256(sample_bytes).hexdigest()
    }
    provenance = sample["review_sample"]
    assert provenance["parent_rows"] == parent["rows"]
    assert (
        provenance["parent_records_sha256"] == parent["output_sha256"]["records.jsonl"]
    )
    assert provenance["selected_source_line_numbers_1based"] == [1, 2, 4, 5]
    assert provenance["limitations"]
    # Non-serving and unapproved flags are carried over untouched.
    assert sample["approved"] is False and sample["serving_ready"] is False


def test_sample_passes_the_shared_import_validator(tmp_path):
    from services.data.models.prediction_review import validate_prediction_import

    build_review_sample(_source(tmp_path), tmp_path / "out", per_band=2)
    sample_dir = tmp_path / "out"
    manifest = json.loads((sample_dir / "contract_manifest.json").read_text("utf-8"))
    records = [
        json.loads(line)
        for line in (sample_dir / "records.jsonl").read_text("utf-8").splitlines()
    ]

    candidate = validate_prediction_import(manifest, records)
    assert len(candidate.records) == 4


def test_rejects_source_whose_bytes_do_not_match_its_manifest(tmp_path):
    with pytest.raises(ValueError, match="checksum"):
        build_review_sample(_source(tmp_path, tamper=True), tmp_path / "out")


def test_refuses_to_write_inside_the_repository(tmp_path):
    inside_repo = Path("artifacts/review_sample_tmp")
    with pytest.raises(ValueError, match="outside the repository"):
        build_review_sample(_source(tmp_path), inside_repo)
    assert not inside_repo.exists()


def test_refuses_existing_output_directory(tmp_path):
    (tmp_path / "out").mkdir()
    with pytest.raises(FileExistsError):
        build_review_sample(_source(tmp_path), tmp_path / "out")
