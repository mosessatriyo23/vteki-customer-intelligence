from __future__ import annotations

import csv
import json
from pathlib import Path

import pytest

from scripts import verify_demo100_reference as ref

ROOT = Path(__file__).resolve().parents[2]
ZIP = ROOT / "fixtures/demo_packages/SINTETIS-demo100-20261203.zip"


def test_reference_has_exact_delivered_aggregates() -> None:
    r = ref.build_reference(ZIP)
    assert r["zip_sha256"] == ref.EXPECTED_ZIP_SHA256
    assert r["profiles"]["rows"] == r["segments"]["rows"] == 100
    assert r["profiles"]["sum"]["retained_revenue"] == "1267334972"
    assert r["profiles"]["sum"]["transaction_count"] == "761"
    assert r["segments"]["sum"]["monetary"] == "1147936440"
    assert r["segments"]["empty"]["recency_days"] == 3
    assert r["segments"]["counts"]["lifecycle"]["OCCASIONAL"] == 48


def test_reference_output_has_no_raw_ids() -> None:
    text = json.dumps(ref.build_reference(ZIP))
    with ref.zipfile.ZipFile(ZIP) as z:
        first = z.read("profiles.csv").decode().splitlines()[1].split(",")[0]
    assert first not in text


def _write(path: Path, rows: list[dict[str, str]]) -> None:
    with path.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)


def _extract(tmp_path: Path) -> tuple[Path, Path]:
    import zipfile

    with zipfile.ZipFile(ZIP) as z:
        z.extract("profiles.csv", tmp_path)
        z.extract("segments.csv", tmp_path)
    return tmp_path / "profiles.csv", tmp_path / "segments.csv"


def test_compare_accepts_identical_and_numeric_format_variants(tmp_path: Path) -> None:
    p, s = _extract(tmp_path)
    rows = list(csv.DictReader(p.open(encoding="utf-8-sig", newline="")))
    rows[0]["retained_revenue"] = rows[0]["retained_revenue"] + ".00"
    _write(tmp_path / "api_p.csv", rows)
    assert ref.compare(ZIP, tmp_path / "api_p.csv", s)["ok"] is True


def test_compare_reports_field_mismatch_without_leaking_ids(tmp_path: Path) -> None:
    p, s = _extract(tmp_path)
    rows = list(csv.DictReader(p.open(encoding="utf-8-sig", newline="")))
    secret = rows[0]["golden_customer_id"]
    rows[0]["transaction_count"] = "999"
    _write(tmp_path / "api_p.csv", rows)
    result = ref.compare(ZIP, tmp_path / "api_p.csv", s)
    assert result["ok"] is False
    assert result["profiles"]["mismatched_fields"] == {"transaction_count": 1}
    assert secret not in json.dumps(result)


def test_compare_rejects_wrong_row_count(tmp_path: Path) -> None:
    p, s = _extract(tmp_path)
    rows = list(csv.DictReader(p.open(encoding="utf-8-sig", newline="")))[:99]
    _write(tmp_path / "api_p.csv", rows)
    assert ref.compare(ZIP, tmp_path / "api_p.csv", s)["ok"] is False


def test_zip_checksum_guard(tmp_path: Path) -> None:
    bad = tmp_path / "x.zip"
    bad.write_bytes(b"not the delivered zip")
    with pytest.raises(ValueError, match="checksum"):
        ref.build_reference(bad)
