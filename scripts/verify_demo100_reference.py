"""Offline, PII-safe comparison of profile/segment exports against the demo100 ZIP.

Prints only aggregates, counts and SHA-256-derived fingerprints, never raw
Golden IDs, names or contacts. No network or DB access.

    python -m scripts.verify_demo100_reference                      # reference JSON
    python -m scripts.verify_demo100_reference --profiles p.csv --segments s.csv
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import sys
import zipfile
from collections import Counter
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

DEFAULT_ZIP = Path("fixtures/demo_packages/SINTETIS-demo100-20261203.zip")
EXPECTED_ZIP_SHA256 = "c88fb8ee48b001bf2d20eaefdeb413e85650f0b14308f716f5f36c5be1b6449d"
KEY = "golden_customer_id"

PROFILE_NUMERIC = [
    "source_identity_count",
    "transaction_count",
    "retained_revenue",
    "visit_count",
    "renewal_count",
]
PROFILE_CATEGORICAL = ["cutoff_at", "identity_status"]
PROFILE_OTHER = ["first_join_date", "last_transaction_at"]
SEGMENT_NUMERIC = [
    "recency_days", "frequency", "monetary", "rfm_window_days", "tenure_days",
    "transactions_60d", "transactions_90d", "revenue_90d",
]  # fmt: skip
SEGMENT_CATEGORICAL = [
    "cutoff_at", "identity_status", "r_score", "f_score", "m_score", "rfm_code", "lifecycle", "rule_version",
]  # fmt: skip
SPECS = {
    "profiles": (PROFILE_NUMERIC, PROFILE_CATEGORICAL, PROFILE_OTHER),
    "segments": (SEGMENT_NUMERIC, SEGMENT_CATEGORICAL, []),
}


def fingerprint(golden_id: str) -> str:
    """Stable pseudonym: first 12 hex chars of SHA-256 over the UTF-8 Golden ID."""
    return hashlib.sha256(golden_id.strip().encode("utf-8")).hexdigest()[:12]


def _norm(field: str, value: str | None, numeric: bool) -> str:
    v = (value or "").strip()
    if v == "" or v.lower() in {"null", "none"}:
        return ""
    if numeric:
        try:
            d = Decimal(v)
        except InvalidOperation:
            return v
        return format(
            d.quantize(Decimal(1)) if d == d.to_integral_value() else d.normalize(), "f"
        )
    if field.endswith("_at"):
        try:
            dt = datetime.fromisoformat(v.replace("Z", "+00:00"))
        except ValueError:
            return v
        if dt.tzinfo is not None:
            return dt.astimezone(timezone.utc).isoformat()
    return v


def _normalize(rows: list[dict[str, str]], kind: str) -> dict[str, dict[str, str]]:
    numeric, categorical, other = SPECS[kind]
    out: dict[str, dict[str, str]] = {}
    for r in rows:
        norm = {
            f: _norm(f, r.get(f), f in numeric) for f in numeric + categorical + other
        }
        out[fingerprint(r[KEY])] = norm
    return out


def _read_csv(data: io.TextIOBase) -> list[dict[str, str]]:
    return list(csv.DictReader(data))


def _aggregate(rows: dict[str, dict[str, str]], kind: str) -> dict[str, Any]:
    numeric, categorical, _ = SPECS[kind]
    agg: dict[str, Any] = {
        "rows": len(rows),
        "sum": {},
        "min": {},
        "max": {},
        "empty": {},
        "counts": {},
    }
    for f in numeric:
        vals = [Decimal(r[f]) for r in rows.values() if r[f] != ""]
        agg["empty"][f] = len(rows) - len(vals)
        if vals:
            agg["sum"][f] = _norm(f, str(sum(vals)), True)
            agg["min"][f] = _norm(f, str(min(vals)), True)
            agg["max"][f] = _norm(f, str(max(vals)), True)
    for f in categorical:
        agg["counts"][f] = dict(sorted(Counter(r[f] for r in rows.values()).items()))
    lines = sorted("|".join([fp, *(r[k] for k in sorted(r))]) for fp, r in rows.items())
    agg["key_set_sha256"] = hashlib.sha256("\n".join(sorted(rows)).encode()).hexdigest()
    agg["row_set_sha256"] = hashlib.sha256("\n".join(lines).encode()).hexdigest()
    return agg


def _load_zip(zip_path: Path) -> dict[str, dict[str, dict[str, str]]]:
    digest = hashlib.sha256(Path(zip_path).read_bytes()).hexdigest()
    if digest != EXPECTED_ZIP_SHA256:
        raise ValueError(f"ZIP checksum mismatch: {digest}")
    with zipfile.ZipFile(zip_path) as z:
        return {
            kind: _normalize(
                _read_csv(
                    io.TextIOWrapper(
                        z.open(f"{kind}.csv"), encoding="utf-8-sig", newline=""
                    )
                ),
                kind,
            )
            for kind in SPECS
        }


def build_reference(zip_path: Path = DEFAULT_ZIP) -> dict[str, Any]:
    data = _load_zip(zip_path)
    return {
        "zip_sha256": EXPECTED_ZIP_SHA256,
        **{k: _aggregate(v, k) for k, v in data.items()},
    }


def _compare_kind(
    expected: dict[str, dict[str, str]], actual: dict[str, dict[str, str]], kind: str
) -> dict[str, Any]:
    mismatched: Counter[str] = Counter()
    for fp in expected.keys() & actual.keys():
        for f, v in expected[fp].items():
            if actual[fp].get(f) != v:
                mismatched[f] += 1
    exp_agg, act_agg = _aggregate(expected, kind), _aggregate(actual, kind)
    result = {
        "expected_rows": len(expected),
        "actual_rows": len(actual),
        "missing_keys": len(expected.keys() - actual.keys()),
        "unexpected_keys": len(actual.keys() - expected.keys()),
        "mismatched_fields": dict(sorted(mismatched.items())),
        "row_set_sha256_match": exp_agg["row_set_sha256"] == act_agg["row_set_sha256"],
    }
    result["ok"] = (
        result["expected_rows"] == result["actual_rows"]
        and not result["missing_keys"]
        and not result["unexpected_keys"]
        and not mismatched
    )
    return result


def compare(zip_path: Path, profiles_csv: Path, segments_csv: Path) -> dict[str, Any]:
    expected = _load_zip(zip_path)
    out: dict[str, Any] = {}
    for kind, path in (("profiles", profiles_csv), ("segments", segments_csv)):
        with Path(path).open(encoding="utf-8-sig", newline="") as fh:
            rows = _read_csv(fh)
        actual = _normalize(rows, kind)
        out[kind] = _compare_kind(expected[kind], actual, kind)
        if len(actual) != len(rows):
            out[kind]["duplicate_keys"] = len(rows) - len(actual)
            out[kind]["ok"] = False
    out["ok"] = all(out[k]["ok"] for k in SPECS)
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--zip", type=Path, default=DEFAULT_ZIP)
    ap.add_argument("--profiles", type=Path)
    ap.add_argument("--segments", type=Path)
    a = ap.parse_args(argv)
    if bool(a.profiles) != bool(a.segments):
        ap.error("--profiles and --segments must be given together")
    if a.profiles:
        result = compare(a.zip, a.profiles, a.segments)
        print(json.dumps(result, indent=2, sort_keys=True))
        return 0 if result["ok"] else 1
    print(json.dumps(build_reference(a.zip), indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
