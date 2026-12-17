"""Read-only comparison to saved offline scoring; reference customer rows are never committed."""

import csv
import json
import os
from pathlib import Path

os.environ.setdefault("JWT_SECRET", "test-only-secret-that-is-long-enough-for-hmac")
os.environ.setdefault("DATABASE_URL", "sqlite://")

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from pydantic import ValidationError

from api.dev_scores import ScoreRequest, score
from api.main import app
from services.data.models.churn_experiment import FEATURES

WORK = Path(
    r"D:\Projects\vteki-customer-intelligence\temp\opencode\generator-refresh-20261205\predictions\work"
)


@pytest.mark.skipif(
    not (WORK / "features/features.csv").exists(),
    reason="Local offline reference absent",
)
def test_saved_offline_scores():
    with (WORK / "features/features.csv").open(newline="", encoding="utf-8") as stream:
        rows = list(csv.DictReader(stream))
    for row in rows:
        row["training_ready"] = False
        for key in FEATURES:
            row[key] = float(row[key]) if row[key] else None
    result = score(ScoreRequest(rows=rows), None)
    assert result["development_only"] is True and result["serving_ready"] is False
    for filename, key, expected in (
        ("churn/predictions.json", "churn_probability", "churn_probability"),
        (
            "retail_purchase30/calibrated_predictions.json",
            "retail_purchase30",
            "calibrated_probability",
        ),
        (
            "renewal60/calibrated_predictions.json",
            "renewal60",
            "calibrated_probability",
        ),
    ):
        reference = json.loads((WORK / filename).read_text(encoding="utf-8"))
        assert len(reference) == len(result["scores"]) == 100
        for actual, saved in zip(result["scores"], reference):
            assert actual["golden_customer_id"] == saved["golden_customer_id"]
            assert actual[key] == pytest.approx(saved[expected], abs=1e-12)


def test_boundary_rejects_bad_rows_and_oversized_batch():
    with pytest.raises(ValidationError):
        ScoreRequest(rows=[{}] * 101)
    with pytest.raises(HTTPException) as error:
        score(ScoreRequest(rows=[{"ground_truth": 1}]), None)
    assert error.value.status_code == 422


def test_requires_auth():
    assert TestClient(app).post("/dev/scores", json={"rows": [{}]}).status_code == 401
