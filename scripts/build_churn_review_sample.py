"""Build a small, labelled review sample from a churn contract bundle.

Selected source lines are copied byte-for-byte. The sample is a transport and
schema check only: it is not a model evaluation, approval, or serving signal.
Output must live outside the repository (``artifacts/`` is not a safe place to
commit from, and nothing here should reach Git).
"""

import argparse
import copy
import hashlib
import json
from collections import Counter
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_PER_BAND = 25
LIMITATIONS = [
    "Band quota sample is not representative or random.",
    "Does not evaluate full model performance.",
    "Parent approval, taxonomy, calibration and serving flags remain unchanged.",
    "Golden Customer presence and registration in the target DB is not tested.",
]


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _inside_repo(path: Path) -> bool:
    return path.resolve().is_relative_to(REPO_ROOT)


def build_review_sample(
    source: Path,
    output: Path,
    *,
    per_band: int = DEFAULT_PER_BAND,
    schema_path: Path | None = None,
) -> dict[str, Any]:
    """Write ``contract_manifest.json`` and ``records.jsonl`` into ``output``."""
    if per_band < 1:
        raise ValueError("per_band must be at least 1")
    if _inside_repo(output):
        raise ValueError("Output must be outside the repository")
    if output.exists():
        raise FileExistsError(f"Output already exists: {output}")

    manifest_bytes = (source / "contract_manifest.json").read_bytes()
    parent = json.loads(manifest_bytes)
    validator = None
    if schema_path is not None:
        import importlib

        jsonschema = importlib.import_module("jsonschema")
        validator = jsonschema.Draft7Validator(
            json.loads(schema_path.read_text("utf-8")),
            format_checker=jsonschema.FormatChecker(),
        )

    digest = hashlib.sha256()
    taken: Counter[str] = Counter()
    full_bands: Counter[str] = Counter()
    lines: list[bytes] = []
    selected: list[dict[str, Any]] = []
    line_numbers: list[int] = []
    total = 0
    with (source / "records.jsonl").open("rb") as stream:
        for number, line in enumerate(stream, start=1):
            digest.update(line)
            if not line.strip():
                continue
            record = json.loads(line)
            total += 1
            band = str(record.get("band"))
            full_bands[band] += 1
            if taken[band] >= per_band:
                continue
            if validator is not None:
                validator.validate(record)
            taken[band] += 1
            lines.append(line)
            selected.append(record)
            line_numbers.append(number)

    parent_hash = parent["output_sha256"]["records.jsonl"]
    if digest.hexdigest() != parent_hash:
        raise ValueError("Source records checksum does not match its manifest")
    if total != parent["rows"]:
        raise ValueError("Source row count does not match its manifest")

    sample_bytes = b"".join(lines)
    sample = copy.deepcopy(parent)
    sample.update(
        rows=len(selected),
        output_sha256={"records.jsonl": _sha256(sample_bytes)},
        counts_by_band=dict(sorted(taken.items())),
        counts_by_contract_status=dict(
            sorted(Counter(r["contract_status"] for r in selected).items())
        ),
        count_meeting_3_reason_codes=sum(bool(r["reason_count_ok"]) for r in selected),
        count_meeting_3_distinct_concepts=sum(
            bool(r["reason_count_ok"] and r["meets_three_distinct_concepts"])
            for r in selected
        ),
    )
    sample["review_sample"] = {
        "purpose": (
            "Transport/schema review only; NOT full model evaluation, "
            "approval, or serving permission"
        ),
        "method": (
            f"First {per_band} physical JSONL lines per band in source order; "
            "emitted in source order"
        ),
        "parent_manifest_sha256": _sha256(manifest_bytes),
        "parent_records_sha256": parent_hash,
        "parent_rows": total,
        "parent_counts_by_band": dict(sorted(full_bands.items())),
        "selected_source_line_numbers_1based": line_numbers,
        "schema_validation": (
            "Draft7Validator + FormatChecker; all sample records valid"
            if validator is not None
            else "not run"
        ),
        "limitations": LIMITATIONS,
    }

    if schema_path is not None:
        sample["review_sample"]["schema_sha256"] = _sha256(schema_path.read_bytes())
    # Fail before writing if source formatting or identities are incompatible.
    from services.data.models.prediction_review import validate_prediction_import

    validate_prediction_import(sample, selected)
    output.mkdir(parents=True)
    (output / "records.jsonl").write_bytes(sample_bytes)
    (output / "contract_manifest.json").write_bytes(
        (json.dumps(sample, indent=2, sort_keys=True, allow_nan=False) + "\n").encode()
    )
    return {
        "output": str(output),
        "rows": len(selected),
        "counts_by_band": dict(sorted(taken.items())),
        "records_sha256": sample["output_sha256"]["records.jsonl"],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--per-band", type=int, default=DEFAULT_PER_BAND)
    parser.add_argument(
        "--schema",
        type=Path,
        default=REPO_ROOT / "contracts/K-04_prediction_record.json",
    )
    args = parser.parse_args()
    result = build_review_sample(
        args.source, args.output, per_band=args.per_band, schema_path=args.schema
    )
    print(json.dumps(result, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
