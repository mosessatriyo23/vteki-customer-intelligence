"""Empirical lifecycle retention table (CLV forward factor); dev, not serving."""

import subprocess
import sys
from datetime import datetime
from pathlib import Path

import pytest

from services.data.identity.cli import run as resolve
from services.data.models.clv_retention import (
    MIN_CELL_CUSTOMERS,
    VERSION,
    build_retention_table,
    qualifying_transactions,
    retention_from_cohort,
)

ROOT = Path(__file__).resolve().parents[2]
HISTORICAL = datetime.fromisoformat("2025-12-05T23:59:59+07:00")


def test_pure_cohort_rates_and_small_cells_are_not_defaulted():
    lifecycle = {f"a{i}": "ACTIVE" for i in range(40)} | {"d1": "DORMANT"}
    retained = {f"a{i}" for i in range(30)}
    table = retention_from_cohort(lifecycle, retained, min_cell=30)
    assert table["ACTIVE"] == {
        "customers": 40,
        "retained": 30,
        "retention_factor": 0.75,
        "status": "ESTIMATED",
    }
    # One customer is not evidence; never substitute a default factor.
    assert table["DORMANT"]["retention_factor"] is None
    assert table["DORMANT"]["status"] == "INSUFFICIENT_DATA"
    assert MIN_CELL_CUSTOMERS == 30


def test_pure_cohort_rejects_retained_customer_outside_cohort():
    with pytest.raises(ValueError):
        retention_from_cohort({"a": "ACTIVE"}, {"b"}, min_cell=1)


@pytest.fixture(scope="module")
def generated(tmp_path_factory):
    root = tmp_path_factory.mktemp("retention")
    inbound = root / "inbound"
    result = subprocess.run(
        [
            sys.executable,
            str(ROOT / "generator" / "generate.py"),
            "--as-of-date",
            "2026-12-05",
            "--customers",
            "300",
            "--output-dir",
            str(inbound),
            "--ground-truth-dir",
            str(root / "truth"),
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr
    resolve(inbound / "crm_customers.csv", root / "resolution", synthetic_aliases=True)
    return inbound, root / "resolution"


def test_table_counts_every_customer_once_and_rates_match_transactions(generated):
    inbound, resolution = generated
    table = build_retention_table(inbound, resolution, HISTORICAL, min_cell=1)
    assert table["version"] == VERSION
    assert table["cutoff_at"] == HISTORICAL.isoformat()
    assert table["outcome_end_at"] == "2026-12-05T23:59:59+07:00"
    assert table["outcome_complete"] is True
    segments = table["segments"]
    total = sum(cell["customers"] for cell in segments.values())
    assert total == table["cohort_customers"] > 0
    end = datetime.fromisoformat("2026-12-05T23:59:59+07:00")
    future = {
        golden
        for golden, moment, _ in qualifying_transactions(inbound, resolution)
        if HISTORICAL < moment <= end
    }
    assert sum(cell["retained"] for cell in segments.values()) == len(
        future & set(table["_cohort"])
    )
    for cell in segments.values():
        assert cell["retention_factor"] == pytest.approx(
            cell["retained"] / cell["customers"]
        )


def test_incomplete_twelve_month_outcome_window_is_rejected(generated):
    inbound, resolution = generated
    with pytest.raises(ValueError, match="outcome window"):
        build_retention_table(
            inbound,
            resolution,
            datetime.fromisoformat("2025-12-06T23:59:59+07:00"),
        )


def test_ground_truth_paths_are_refused(generated, tmp_path):
    inbound, resolution = generated
    with pytest.raises(ValueError, match="ground_truth"):
        build_retention_table(tmp_path / "ground_truth", resolution, HISTORICAL)
