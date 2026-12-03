"""Read-only offline counts and SHA-256 for an existing churn contract bundle."""

import argparse
import hashlib
import json
from collections import Counter
from pathlib import Path


def verify(directory: Path) -> dict:
    manifest = json.loads((directory / "contract_manifest.json").read_text("utf-8"))
    digest = hashlib.sha256()
    statuses: Counter[str] = Counter()
    bands: Counter[str] = Counter()
    reasons: Counter[str] = Counter()
    rows = with_prediction_id = null_valid_until = 0
    with (directory / "records.jsonl").open("rb") as stream:
        for line in stream:
            digest.update(line)
            if not line.strip():
                continue
            record = json.loads(line)
            rows += 1
            statuses[record["contract_status"]] += 1
            bands[str(record.get("band"))] += 1
            reasons.update(record.get("contract_status_reasons", []))
            with_prediction_id += "prediction_id" in record
            null_valid_until += record.get("valid_until") is None
    if rows != manifest["rows"]:
        raise ValueError("Manifest row count does not match records")
    actual = digest.hexdigest()
    return {
        "path": str(directory),
        "rows": rows,
        "sha256": actual,
        "hash_matches": actual == manifest["output_sha256"]["records.jsonl"],
        "status": dict(statuses),
        "band": dict(bands),
        "status_reasons": dict(reasons),
        "with_prediction_id": with_prediction_id,
        "null_valid_until": null_valid_until,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    args = parser.parse_args()
    result = verify(args.directory)
    print(json.dumps(result, indent=2, sort_keys=True))
    if not result["hash_matches"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
