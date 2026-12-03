"""Export a bounded source-only schema-v2 demo; never connects to a database.

Run from repository root: python -m scripts.prepare_synthetic_demo_package --help
"""

from __future__ import annotations

import argparse
import csv
import json
import shutil
import tempfile
from itertools import islice
from pathlib import Path

from services.data.ingestion.contracts import SCHEMA_VERSION, TABLES
from services.data.ingestion.validator import BatchValidator, sha256


def prepare_package(source: Path, output: Path, customers: int = 100) -> dict:
    """Select first N CRM source rows, retain linked records, validate, then publish.

    Existing outputs are never reused. Missing linked histories fail validation;
    IDs, amounts, timestamps and statuses are never repaired or regenerated.
    """
    source, output = Path(source).resolve(), Path(output).resolve()
    if not 1 <= customers <= 200:
        raise ValueError("customers must be between 1 and 200 source CRM rows")
    if output.exists():
        raise FileExistsError(output)
    if source in output.parents or output in source.parents:
        raise ValueError("Output must be separate from the source directory")
    manifest_path = source / "generation_manifest.json"
    source_hash = sha256(manifest_path)
    original = json.loads(manifest_path.read_text(encoding="utf-8"))
    if original.get("schema_version") != SCHEMA_VERSION or set(
        original.get("tables", {})
    ) != set(TABLES):
        raise ValueError("Source must declare exactly the ten schema-v2 source tables")
    for name in TABLES:
        if sha256(source / name) != original["tables"][name]["sha256"]:
            raise ValueError(f"Source checksum mismatch: {name}")
    with (source / "crm_customers.csv").open(newline="", encoding="utf-8") as stream:
        selected = list(islice(csv.DictReader(stream), customers))
    if len(selected) != customers:
        raise ValueError("Source has fewer CRM rows than requested")
    source_ids = {r["crm_customer_id"] for r in selected}
    transaction_ids: set[str] = set()
    filters = {
        "crm_customers.csv": lambda r: r["crm_customer_id"] in source_ids,
        "transactions.csv": lambda r: r["source_customer_ref"] in source_ids,
        "transaction_items.csv": lambda r: r["source_transaction_id"]
        in transaction_ids,
        "app_events.csv": lambda r: r["source_customer_id"] in source_ids,
        "service_cases.csv": lambda r: r["source_customer_ref"] in source_ids,
        "consent_events.csv": lambda r: r["source_customer_ref"] in source_ids,
        "membership_events.csv": lambda r: r["source_customer_ref"] in source_ids,
        "customer_visits.csv": lambda r: r["source_customer_ref"] in source_ids
        and r["source_transaction_id"] in transaction_ids,
    }
    # Explicit order: transactions establish the keys used by items and visits.
    order = list(TABLES)
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="demo-package-", dir=output.parent) as temp:
        staging = Path(temp) / "package"
        staging.mkdir()
        tables = {}
        for name in order:
            contract = TABLES[name]
            count = 0
            if name in {"branches.csv", "catalogue_items.csv"}:
                shutil.copyfile(source / name, staging / name)
                with (staging / name).open(newline="", encoding="utf-8") as stream:
                    count = sum(1 for _ in csv.DictReader(stream))
            else:
                with (
                    (source / name).open(newline="", encoding="utf-8") as stream,
                    (staging / name).open("w", newline="", encoding="utf-8") as target,
                ):
                    reader = csv.DictReader(stream)
                    if tuple(reader.fieldnames or ()) != contract.fields:
                        raise ValueError(f"Source header mismatch: {name}")
                    writer = csv.DictWriter(
                        target, fieldnames=contract.fields, lineterminator="\n"
                    )
                    writer.writeheader()
                    for row in reader:
                        if filters[name](row):
                            writer.writerow(row)
                            count += 1
                            if name == "transactions.csv":
                                transaction_ids.add(row["source_transaction_id"])
            tables[name] = {
                "row_count": count,
                "schema_version": SCHEMA_VERSION,
                "sha256": sha256(staging / name),
            }
        # Do not inherit latent population, trajectory or duplicate-truth claims.
        manifest = {
            key: original[key]
            for key in (
                "schema_version",
                "as_of_date",
                "seed",
                "observation_period",
                "timezone",
            )
        }
        manifest.update(
            generator="vteki-offline-source-subset",
            tables=tables,
            volumes={
                name.removesuffix(".csv"): meta["row_count"]
                for name, meta in tables.items()
            },
            checksums_sha256={name: meta["sha256"] for name, meta in tables.items()},
            provenance={
                "source_manifest_sha256": source_hash,
                "selection": "first CRM rows in source file order",
                "source_crm_rows": customers,
                "identity_approval": "NOT_ESTABLISHED",
            },
        )
        (staging / "generation_manifest.json").write_text(
            json.dumps(manifest, sort_keys=True, indent=2) + "\n", encoding="utf-8"
        )
        # Detect input changes before publishing any package.
        if sha256(manifest_path) != source_hash or any(
            sha256(source / name) != original["tables"][name]["sha256"]
            for name in TABLES
        ):
            raise ValueError("Source checksum changed during export")
        report = BatchValidator().validate(staging)
        if not report.valid:
            raise ValueError(f"Subset validation failed: {report.to_dict()}")
        staging.rename(output)  # output must not exist; never overwrite a package
    return {
        "manifest_sha256": sha256(output / "generation_manifest.json"),
        "validation": report.to_dict(),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--inbound", type=Path, default=Path("inbound/2026-09-06"))
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument(
        "--customers",
        type=int,
        default=100,
        help="Source CRM rows (1–200), not true/approved customers",
    )
    args = parser.parse_args()
    print(
        json.dumps(prepare_package(args.inbound, args.output, args.customers), indent=2)
    )


if __name__ == "__main__":
    main()
