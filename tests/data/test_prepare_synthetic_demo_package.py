"""Offline bounded packages preserve source rows, not latent customer truth."""

import argparse
import csv
import json
from datetime import date

import pytest

from generator.generate import run
from scripts.prepare_synthetic_demo_package import prepare_package
from services.data.ingestion.contracts import TABLES
from services.data.ingestion.validator import BatchValidator, sha256


def rows(path):
    with path.open(newline="", encoding="utf-8") as stream:
        return list(csv.DictReader(stream))


@pytest.fixture
def source(tmp_path):
    inbound = tmp_path / "source"
    run(
        argparse.Namespace(
            seed=20260906,
            customers=20,
            as_of_date=date(2026, 9, 6),
            output_dir=inbound,
            ground_truth_dir=tmp_path / "truth",
        )
    )
    return inbound


def test_subset_is_valid_and_preserves_all_foreign_keys(source, tmp_path):
    output = tmp_path / "demo"
    prepare_package(source, output, customers=10)
    report = BatchValidator().validate(output)
    assert report.valid, report.to_dict()
    actual = {name: rows(output / name) for name in TABLES}
    assert actual["crm_customers.csv"] == rows(source / "crm_customers.csv")[:10]
    ids = {r["crm_customer_id"] for r in actual["crm_customers.csv"]}
    txids = {r["source_transaction_id"] for r in actual["transactions.csv"]}
    for name, contract in TABLES.items():
        for field, parent, pk in contract.references:
            parent_ids = {r[pk] for r in actual[parent]}
            assert all(not r[field] or r[field] in parent_ids for r in actual[name])
    for name in ("branches.csv", "catalogue_items.csv"):
        assert (output / name).read_bytes() == (source / name).read_bytes()
    for name, field in (
        ("transactions.csv", "source_customer_ref"),
        ("app_events.csv", "source_customer_id"),
        ("consent_events.csv", "source_customer_ref"),
        ("service_cases.csv", "source_customer_ref"),
        ("membership_events.csv", "source_customer_ref"),
    ):
        assert actual[name] == [r for r in rows(source / name) if r[field] in ids]
    assert actual["transaction_items.csv"] == [
        r
        for r in rows(source / "transaction_items.csv")
        if r["source_transaction_id"] in txids
    ]
    assert actual["customer_visits.csv"] == [
        r
        for r in rows(source / "customer_visits.csv")
        if r["source_customer_ref"] in ids and r["source_transaction_id"] in txids
    ]


def test_deterministic_bytes_and_no_ground_truth_claims(source, tmp_path):
    # A neighboring evaluation file must never be copied or consumed.
    (source / "identity_mapping.csv").write_text("not source data", encoding="utf-8")
    first, second = tmp_path / "one", tmp_path / "two"
    prepare_package(source, first, customers=10)
    prepare_package(source, second, customers=10)
    assert {p.name: p.read_bytes() for p in first.iterdir()} == {
        p.name: p.read_bytes() for p in second.iterdir()
    }
    assert {p.name for p in first.iterdir()} == set(TABLES) | {
        "generation_manifest.json"
    }
    manifest = json.loads((first / "generation_manifest.json").read_text())
    assert not any(
        "ground_truth" in k or "golden" in k or "trajectory" in k for k in manifest
    )
    assert "duplicate_source_records" not in manifest
    assert manifest["provenance"]["source_manifest_sha256"] == sha256(
        source / "generation_manifest.json"
    )
    assert manifest["provenance"]["selection"] == "first CRM rows in source file order"


def test_existing_output_is_never_overwritten(source, tmp_path):
    output = tmp_path / "existing"
    output.mkdir()
    with pytest.raises(FileExistsError):
        prepare_package(source, output, customers=10)
    assert not list(output.iterdir())


@pytest.mark.parametrize("customers", [0, -1, 201])
def test_customer_bound_rejected_before_output(source, tmp_path, customers):
    output = tmp_path / "demo"
    with pytest.raises(ValueError):
        prepare_package(source, output, customers=customers)
    assert not output.exists()


def test_corrupt_source_rejected_without_publishing(source, tmp_path):
    with (source / "transactions.csv").open("a", encoding="utf-8") as stream:
        stream.write("corrupt\n")
    output = tmp_path / "demo"
    with pytest.raises(ValueError, match="checksum"):
        prepare_package(source, output, customers=10)
    assert not output.exists()
