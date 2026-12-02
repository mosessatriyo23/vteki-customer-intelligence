"""Pure validation for the read-only Moses prediction review handoff."""

from __future__ import annotations

import hashlib
import json
import math
from dataclasses import dataclass
from datetime import datetime
from typing import Any
from uuid import UUID

DEFAULT_MAX_RECORDS = 100_000
DEFAULT_MAX_MANIFEST_BYTES = 1 * 1024 * 1024
DEFAULT_MAX_RECORDS_BYTES = 200 * 1024 * 1024


class ImportSizeLimitError(ValueError):
    """Raised when a prediction import exceeds configured record or byte limits."""

    error_code = "IMPORT_PAYLOAD_TOO_LARGE"


@dataclass(frozen=True)
class PredictionImport:
    model_version: str
    feature_set_version: str
    label_version: str
    prediction_type: str
    producer_version: str
    manifest_hash: str
    records: tuple[dict[str, Any], ...]


# Statuses the producer or an approved contract can state. Anything else
# (including a missing field) is rejected rather than stored as "unknown".
CONTRACT_STATUSES = frozenset({"CONTRACT_COMPLIANT", "SCHEMA_PARTIAL", "INVALID_SCORE"})
# Column widths of ml.prediction_review_*; checked here so a long value is a
# clear validation error, not a database error carrying the artifact's data.
MAX_PRODUCER_VERSION = 64
MAX_PREDICTION_TYPE = 64
MAX_BAND = 32


def _finite_score(value: Any) -> bool:
    return (
        not isinstance(value, bool)
        and isinstance(value, (int, float))
        and math.isfinite(value)
        and 0 <= value <= 1
    )


def _cutoff_instant(value: str) -> datetime:
    """Parse an aware ISO cutoff, matching the producer and NBA loader parsers."""
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as error:
        raise ValueError("cutoff_at is not a valid ISO timestamp") from error
    if parsed.utcoffset() is None:
        raise ValueError("cutoff_at must include a timezone offset")
    return parsed


def validate_prediction_import(
    manifest: dict[str, Any],
    records: list[dict[str, Any]],
    *,
    max_records: int = DEFAULT_MAX_RECORDS,
    max_manifest_bytes: int = DEFAULT_MAX_MANIFEST_BYTES,
    max_records_bytes: int = DEFAULT_MAX_RECORDS_BYTES,
) -> PredictionImport:
    """Accept only the explicitly non-serving Moses contract artifact.

    This review handoff preserves source versions and per-record evidence. It
    never marks records serving-ready or authorizes use in the NBA engine.
    """
    if not isinstance(manifest, dict) or not isinstance(records, list) or not records:
        raise ValueError("A manifest and a non-empty record list are required")
    manifest_bytes = len(
        json.dumps(manifest, sort_keys=True, allow_nan=False).encode("utf-8")
    )
    if manifest_bytes > max_manifest_bytes:
        raise ImportSizeLimitError(
            f"Manifest exceeds maximum allowed size ({max_manifest_bytes} bytes)"
        )
    if manifest.get("development_only") is not True:
        raise ValueError("Only development-only artifacts can enter this review queue")
    if (
        manifest.get("serving_ready") is not False
        or manifest.get("approved") is not False
    ):
        raise ValueError(
            "Serving-ready or approved artifacts are not accepted by this importer"
        )
    if manifest.get("prediction_id_produced") is not False:
        raise ValueError(
            "Unexpected prediction identity contract; review its adapter first"
        )
    if len(records) > max_records:
        raise ImportSizeLimitError(
            f"At most {max_records:,} records can be imported at once"
        )
    if manifest.get("rows") != len(records):
        raise ValueError("Record count does not match the source manifest")

    versions: dict[str, str] = {}
    for version_name in ("model_version", "feature_set_version", "label_version"):
        value = manifest.get(version_name)
        if not isinstance(value, str) or not value.strip() or len(value) > 128:
            raise ValueError(f"{version_name} is missing or invalid")
        versions[version_name] = value

    prediction_type = manifest.get("prediction_type")
    producer_version = manifest.get("producer_version")
    if not isinstance(prediction_type, str) or not prediction_type.strip():
        raise ValueError("prediction_type is missing")
    if len(prediction_type) > 64:
        raise ValueError("prediction_type is too long")
    if not isinstance(producer_version, str) or not producer_version.strip():
        raise ValueError("producer_version is missing")
    if len(producer_version) > 64:
        raise ValueError("producer_version is too long")
    if len(prediction_type) > MAX_PREDICTION_TYPE:
        raise ValueError("prediction_type is too long")
    if len(producer_version) > MAX_PRODUCER_VERSION:
        raise ValueError("producer_version is too long")

    canonical_lines: list[str] = []
    seen: set[tuple[str, datetime]] = set()
    total_record_bytes = 0
    for row in records:
        if not isinstance(row, dict):
            raise ValueError("Every prediction record must be an object")
        row_bytes = len(
            json.dumps(row, sort_keys=True, allow_nan=False).encode("utf-8")
        )
        total_record_bytes += row_bytes
        if total_record_bytes > max_records_bytes:
            raise ImportSizeLimitError(
                f"Records payload exceeds maximum allowed size ({max_records_bytes} bytes)"
            )
        if any(
            row.get(version_name) != version_value
            for version_name, version_value in versions.items()
        ):
            raise ValueError("A row's model or data version differs from its manifest")
        customer_id = row.get("customer_id")
        cutoff_at = row.get("cutoff_at")
        if not isinstance(customer_id, str) or not isinstance(cutoff_at, str):
            raise ValueError("Every row needs its Golden Customer ID and cutoff")
        try:
            UUID(customer_id)
        except ValueError as error:
            raise ValueError("customer_id must be a Golden Customer UUID") from error
        # The NBA loader orders by parsed instant; keep that key unique here.
        record_identity = (customer_id, _cutoff_instant(cutoff_at))
        if record_identity in seen:
            raise ValueError("Duplicate customer and cutoff in imported predictions")
        seen.add(record_identity)

        score = row.get("score")
        if score is not None and not _finite_score(score):
            raise ValueError("Prediction scores must be finite numbers between 0 and 1")
        if (
            not isinstance(row.get("contract_status"), str)
            or row["contract_status"] not in CONTRACT_STATUSES
        ):
            raise ValueError("Every row needs a recognized contract_status")
        band = row.get("band")
        if band is not None and (not isinstance(band, str) or len(band) > MAX_BAND):
            raise ValueError("band must be a short string or empty")
        reason_codes = row.get("reason_codes")
        if not isinstance(reason_codes, list):
            raise ValueError("Every row must preserve its source reason_codes list")
        if row.get("serving_ready") is not False or row.get("approved") is not False:
            raise ValueError("Rows must remain explicitly non-serving and unapproved")
        canonical_lines.append(json.dumps(row, sort_keys=True, allow_nan=False))

    record_bytes = ("\n".join(canonical_lines) + "\n").encode("utf-8")
    hashes = manifest.get("output_sha256")
    if not isinstance(hashes, dict):
        raise ValueError("Manifest output_sha256 is missing or invalid")
    expected_hash = hashes.get("records.jsonl")
    if (
        not isinstance(expected_hash, str)
        or hashlib.sha256(record_bytes).hexdigest() != expected_hash
    ):
        raise ValueError(
            "Prediction records checksum does not match the Moses manifest"
        )

    manifest_hash = hashlib.sha256(
        json.dumps(manifest, sort_keys=True, allow_nan=False).encode("utf-8")
    ).hexdigest()
    return PredictionImport(
        model_version=versions["model_version"],
        feature_set_version=versions["feature_set_version"],
        label_version=versions["label_version"],
        prediction_type=prediction_type,
        producer_version=producer_version,
        manifest_hash=manifest_hash,
        records=tuple(records),
    )
