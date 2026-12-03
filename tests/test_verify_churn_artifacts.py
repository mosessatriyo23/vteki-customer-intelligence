import hashlib
import json

import pytest

from scripts.verify_churn_artifacts import verify


def _make(tmp_path, *, rows=2, tamper=False):
    records = [
        {"contract_status": "SCHEMA_PARTIAL", "band": "LOW", "valid_until": None},
        {"contract_status": "SCHEMA_PARTIAL", "band": "HIGH", "valid_until": None},
    ][:rows]
    data = ("\n".join(json.dumps(r, sort_keys=True) for r in records) + "\n").encode()
    (tmp_path / "records.jsonl").write_bytes(data)
    manifest = {
        "rows": 2,
        "output_sha256": {"records.jsonl": hashlib.sha256(data).hexdigest()},
    }
    if tamper:
        (tmp_path / "records.jsonl").write_bytes(data + b" ")
    (tmp_path / "contract_manifest.json").write_text(json.dumps(manifest))
    return tmp_path


def test_reports_counts_and_hash_match(tmp_path):
    result = verify(_make(tmp_path))
    assert result["rows"] == 2
    assert result["hash_matches"] is True
    assert result["status"] == {"SCHEMA_PARTIAL": 2}
    assert result["band"] == {"LOW": 1, "HIGH": 1}
    assert result["null_valid_until"] == 2
    assert result["with_prediction_id"] == 0


def test_detects_tampered_file(tmp_path):
    assert verify(_make(tmp_path, tamper=True))["hash_matches"] is False


def test_detects_row_count_mismatch(tmp_path):
    with pytest.raises(ValueError, match="row count"):
        verify(_make(tmp_path, rows=1))
