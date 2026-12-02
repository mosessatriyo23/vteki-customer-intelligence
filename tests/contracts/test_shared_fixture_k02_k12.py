"""K-02 catalogue schema and K-12 shared test fixture integrity.

The fixture under fixtures/intg_v1/ is SYNTHETIC development data. These tests
verify what it actually contains; they do not certify business approval.
"""

import csv
import hashlib
import json
from pathlib import Path

import jsonschema
import pytest

ROOT = Path(__file__).resolve().parents[2]
FIXTURE = ROOT / "fixtures" / "intg_v1"
MANIFEST = FIXTURE / "generation_manifest.json"
K02 = ROOT / "contracts" / "K-02_catalogue_item.json"


def manifest() -> dict:
    return json.loads(MANIFEST.read_text(encoding="utf-8"))


def rows(name: str) -> list[dict]:
    with (FIXTURE / name).open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


# ---- K-12 -----------------------------------------------------------------


def test_k12_fixture_matches_its_recorded_checksums():
    """A silently edited fixture must fail here, not during a demo."""
    recorded = manifest()["checksums_sha256"]
    assert recorded, "The manifest must record checksums"
    for name, expected in recorded.items():
        actual = hashlib.sha256((FIXTURE / name).read_bytes()).hexdigest()
        assert actual == expected, f"{name} no longer matches its manifest checksum"


def test_k12_fixture_is_the_seeded_two_thousand_customer_sample():
    data = manifest()
    assert data["golden_customers"] == 2000
    assert data["seed"] == 20260906
    assert data["generator"] == "vteki-synthetic-data"
    # Duplicate source records exist on purpose, to exercise identity matching.
    assert data["duplicate_source_records"] > 0
    assert len(rows("crm_customers.csv")) == data["volumes"]["crm_customers"]


@pytest.mark.parametrize(
    "name",
    [
        "app_events.csv",
        "branches.csv",
        "catalogue_items.csv",
        "consent_events.csv",
        "crm_customers.csv",
        "service_cases.csv",
        "transaction_items.csv",
        "transactions.csv",
    ],
)
def test_k12_every_declared_table_exists_with_the_declared_row_count(name):
    volumes = manifest()["volumes"]
    assert len(rows(name)) == volumes[name.removesuffix(".csv")]


def test_k12_ground_truth_is_kept_outside_the_shared_fixture():
    """Labels must not leak into the fixture consumed by every module."""
    data = manifest()
    assert "development evaluation only" in data["ground_truth_dir"]
    assert not (FIXTURE / "identity_mapping.csv").exists()
    present = {path.name for path in FIXTURE.iterdir()}
    assert present.isdisjoint(set(data["ground_truth_checksums_sha256"]))


# ---- K-02 -----------------------------------------------------------------


def catalogue_payload(row: dict) -> dict:
    return {
        "item_code": row["item_code"],
        "item_type": row["item_type"],
        "name": row["name"],
        "category": row["category"],
        "subcategory": row["subcategory"],
        "list_price": int(row["list_price"]),
        "duration_minutes": (
            int(row["duration_minutes"]) if row["duration_minutes"] else None
        ),
        "availability_flag": row["availability_flag"] == "True",
        "suitability_flags": json.loads(row["suitability_flags"]),
        "approved_facts": json.loads(row["approved_facts"]),
        "status": row["status"],
    }


def validator() -> jsonschema.Draft7Validator:
    schema = json.loads(K02.read_text(encoding="utf-8"))
    jsonschema.Draft7Validator.check_schema(schema)
    return jsonschema.Draft7Validator(schema, format_checker=jsonschema.FormatChecker())


def test_k02_validates_every_real_catalogue_row():
    check = validator()
    items = rows("catalogue_items.csv")
    assert items, "The fixture must contain catalogue items"
    for row in items:
        errors = sorted(check.iter_errors(catalogue_payload(row)), key=str)
        assert errors == [], f"{row['item_code']}: {[e.message for e in errors]}"


def test_k02_covers_both_item_types_and_both_statuses():
    items = [catalogue_payload(row) for row in rows("catalogue_items.csv")]
    assert {item["item_type"] for item in items} == {"PRODUCT", "SERVICE"}
    assert {item["status"] for item in items} == {"ACTIVE", "DISCONTINUED"}
    services = [item for item in items if item["item_type"] == "SERVICE"]
    assert all(item["duration_minutes"] for item in services)


@pytest.mark.parametrize(
    "patch",
    [
        {"list_price": 0},
        {"list_price": -1},
        {"item_type": "BUNDLE"},
        {"status": "DRAFT"},
        {"approved_facts": "retail_product"},
        {"suitability_flags": "retail"},
        {"item_type": "SERVICE", "duration_minutes": None},
        {"unexpected_claim": "cures acne"},
    ],
)
def test_k02_rejects_catalogue_rows_that_would_mislead_a_message(patch):
    row = catalogue_payload(rows("catalogue_items.csv")[0])
    row.update(patch)
    assert sorted(validator().iter_errors(row), key=str) != []
