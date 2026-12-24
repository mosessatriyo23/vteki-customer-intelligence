"""Offline demo orchestration, callable only: no URL, env lookup, or CLI credentials.

Caller must supply an explicitly isolated, migrated PostgreSQL sessionmaker and
isolated_database=True (the callable equivalent of --isolated-database). Never
supply a production factory. Requires exclusive use of an EMPTY data database;
preflight is not a concurrency lock. Stages commit separately: on failure STOP,
retain the isolated database for investigation; there is no automatic cleanup or
end-to-end rollback. A repeat is rejected before writes, not resumed.
"""

from __future__ import annotations

import csv
import json
import tempfile
from datetime import datetime
from pathlib import Path, PurePosixPath
from zipfile import ZipFile

from services.data.ingestion.contracts import TABLES
from services.data.ingestion.validator import BatchValidator, sha256

PACKAGE = (
    Path(__file__).resolve().parents[1]
    / "fixtures/demo_packages/SINTETIS-demo100-20261203.zip"
)
PACKAGE_SHA256 = "c88fb8ee48b001bf2d20eaefdeb413e85650f0b14308f716f5f36c5be1b6449d"
CUTOFF = datetime.fromisoformat("2026-09-06T23:59:59+07:00")


#: Delivered packages the publisher accepts: ZIP name -> (SHA-256, inclusive cutoff).
KNOWN_PACKAGES = {
    "SINTETIS-demo100-20261203.zip": (PACKAGE_SHA256, CUTOFF),
    "SINTETIS-demo100-20261205.zip": (
        "3f03f130d1a2eb39f7e3f9f49b56ec4f95982bed24ffd6b2d594ba4bafd94e56",
        datetime.fromisoformat("2026-12-05T23:59:59+07:00"),
    ),
}


def extract_source_package(
    archive: Path, destination: Path, expected_sha256: str | None = None
) -> Path:
    """Verify the delivered ZIP before reading; copy only 11 source members."""
    if sha256(archive) != (expected_sha256 or PACKAGE_SHA256):
        raise ValueError("Demo ZIP checksum mismatch")
    expected = {"package/" + name for name in TABLES} | {
        "package/generation_manifest.json"
    }
    with ZipFile(archive) as zipped:
        members = zipped.infolist()
        # Defense in depth beyond the pin: pinned packages are 20 members, <1 MiB.
        if len(members) > 64 or sum(m.file_size for m in members) > 8 * 1024 * 1024:
            raise ValueError("Archive limits exceeded")
        names = zipped.namelist()
        for name in names:
            path = PurePosixPath(name)
            if path.is_absolute() or ".." in path.parts or "\\" in name or ":" in name:
                raise ValueError("Unsafe archive member")
        if len(names) != len(set(names)) or not expected <= set(names):
            raise ValueError("Missing or duplicate archive members")
        destination.mkdir()  # never overwrite existing output
        for name in sorted(expected):
            (destination / PurePosixPath(name).name).write_bytes(zipped.read(name))
    return destination


def raw_rows_match(session, source: Path, batch_id: str, filename: str) -> bool:
    """Persisted raw payloads equal the pinned CSV rows (order-insensitive)."""
    from sqlalchemy import select

    from api.models import IngestionRawRow

    with (source / filename).open(newline="", encoding="utf-8") as stream:
        expected = list(csv.DictReader(stream))
    stored = session.scalars(
        select(IngestionRawRow).where(
            IngestionRawRow.batch_id == batch_id,
            IngestionRawRow.table_name == filename,
        )
    ).all()
    return sorted(json.dumps(r.payload, sort_keys=True) for r in stored) == sorted(
        json.dumps(r, sort_keys=True) for r in expected
    )


def run(
    session_factory,
    *,
    isolated_database: bool = False,
    package_name: str = PACKAGE.name,
) -> dict:
    """Load a pinned synthetic package and return verified persisted evidence.

    ``package_name`` must be one of ``KNOWN_PACKAGES`` (pinned hash + cutoff).
    This is a retrospective development snapshot, not historical PIT evidence or
    identity approval. Importing this module never initializes API DB settings.
    """
    if isolated_database is not True:
        raise ValueError("Explicit isolated_database=True acknowledgement required")
    if package_name not in KNOWN_PACKAGES:
        raise ValueError("Unknown demo package; only pinned packages are accepted")
    package = PACKAGE.with_name(package_name)
    package_sha256, cutoff = KNOWN_PACKAGES[package_name]

    # Lazy imports: no ambient DATABASE_URL is used to choose the target.
    from sqlalchemy import func, select, text

    from api.models import (
        Base,
        GoldenCustomer,
        IngestionBatch,
        ProfileSnapshot,
        RFMLifecycleSnapshot,
    )
    from services.data.customer360.profile import build_profiles
    from services.data.customer360.publish import publish_serving_snapshots
    from services.data.identity.cli import MAPPING_FIELDS
    from services.data.identity.cli import run as resolve_bundle
    from services.data.identity.registry import PersistentIdentityRegistry
    from services.data.identity.resolver import resolve_csv
    from services.data.ingestion.pg_loader import PostgresIngestionLoader
    from services.data.ingestion.source_tables import SOURCE_TABLES
    from services.data.segmentation.snapshot import build_segments

    with session_factory() as session:
        if session.get_bind().dialect.name != "postgresql":
            raise ValueError("Only isolated PostgreSQL is supported")
        for table in Base.metadata.sorted_tables:
            if table.schema in {
                "stg",
                "source",
                "identity",
                "customer360",
                "segmentation",
            }:
                probe = select(table).limit(1)
                if table.fullname == "identity.identity_history_coverage":
                    # Migration 0023 always seeds this customer-free singleton.
                    # It inserts the row and creates its append-only trigger in
                    # the same transaction. Match xmin to that catalog witness:
                    # later UPDATE/reinsert claims are NOT migration metadata.
                    # Separate clock_timestamp() calls need not be equal. All
                    # mapping/history and other operational tables still must
                    # be empty (including migration backfills from old data).
                    # Fail closed if the witness is missing or has changed;
                    # this requires a freshly migrated, not restored database.
                    probe = probe.where(
                        text(
                            "NOT EXISTS (SELECT 1 FROM pg_catalog.pg_trigger "
                            "WHERE tgrelid = to_regclass("
                            "'identity.identity_history_coverage') "
                            "AND tgname = 'enforce_append_only' "
                            "AND pg_trigger.xmin = "
                            "identity.identity_history_coverage.xmin "
                            "AND singleton_id = 1 "
                            "AND coverage_started_at <= recorded_at)"
                        )
                    )
                if session.scalar(probe) is not None:
                    raise ValueError(
                        f"Requires EMPTY isolated data schemas: {table.fullname}"
                    )

    with tempfile.TemporaryDirectory(prefix="synthetic-isolated-") as temp:
        root = Path(temp)
        source = extract_source_package(package, root / "package", package_sha256)
        validation = BatchValidator().validate(source)
        if not validation.valid:
            raise ValueError(f"Invalid source package: {validation.to_dict()}")
        manifest = json.loads(
            (source / "generation_manifest.json").read_text(encoding="utf-8")
        )
        result = resolve_csv(source / "crm_customers.csv", synthetic_aliases=True)
        if any(row["decision"] == "REVIEW" for row in result["decisions"]):
            raise ValueError("Demo requires all identities to remain PROVISIONAL")
        loaded = PostgresIngestionLoader(session_factory).ingest(source)
        if loaded["status"] != "LOADED":
            raise ValueError(f"Source ingestion stopped: {loaded}")
        batch_id = loaded["batch_id"]
        version = "synthetic-demo100-" + batch_id[:16]
        with session_factory() as session:
            registry = PersistentIdentityRegistry(session)
            registry.apply_resolution_batch(batch_id, version, result)
            mapping = registry.get_existing_mapping()
            statuses = {row.status for row in session.scalars(select(GoldenCustomer))}
            if statuses != {"PROVISIONAL"}:
                raise ValueError("Persistent identities are not all PROVISIONAL")

        # Rebuild BOTH consumers from the exact persisted mapping, not offline IDs.
        prior = root / "persisted-mapping.csv"
        with prior.open("w", newline="", encoding="utf-8") as stream:
            writer = csv.DictWriter(
                stream, fieldnames=MAPPING_FIELDS, lineterminator="\n"
            )
            writer.writeheader()
            writer.writerows(
                {
                    "source_customer_id": source_id,
                    "golden_customer_id": golden_id,
                    "resolver_version": version,
                }
                for source_id, golden_id in sorted(mapping.items())
            )
        resolution = root / "resolution"
        resolve_bundle(
            source / "crm_customers.csv",
            resolution,
            synthetic_aliases=True,
            prior_mapping=prior,
        )
        with (resolution / "mapping.csv").open(newline="", encoding="utf-8") as stream:
            rebuilt = {
                r["source_customer_id"]: r["golden_customer_id"]
                for r in csv.DictReader(stream)
            }
        if rebuilt != mapping:
            raise ValueError(
                "Rebuilt resolver mapping differs from persistent registry"
            )
        profiles = build_profiles(source, resolution, cutoff, identity_mapping=mapping)
        segments = build_segments(source, resolution, cutoff)
        if {r["identity_status"] for r in profiles + segments} != {"PROVISIONAL"}:
            raise ValueError("Only PROVISIONAL demo snapshots may be published")
        published = publish_serving_snapshots(
            session_factory,
            profiles=profiles,
            segments=segments,
            batch_id=batch_id,
            registry_version=version,
        )
        with session_factory() as session:
            persisted = PersistentIdentityRegistry(session).get_existing_mapping()
            if persisted != mapping or set(persisted) != {
                row["source_customer_id"] for row in result["mapping"]
            }:
                raise ValueError("Persistent mapping coverage mismatch")
            if {row.status for row in session.scalars(select(GoldenCustomer))} != {
                "PROVISIONAL"
            }:
                raise ValueError("Persistent identity status mismatch")
            batch = session.get(IngestionBatch, batch_id)
            if (
                batch.status != "PUBLISHED"
                or batch.table_checksums != manifest["tables"]
            ):
                raise ValueError("Source batch readback mismatch")
            counts = {}
            for filename, meta in manifest["tables"].items():
                table = SOURCE_TABLES[filename.removesuffix(".csv")]
                counts[filename] = session.scalar(
                    select(func.count()).select_from(table)
                )
                if counts[filename] != meta["row_count"]:
                    raise ValueError(f"Typed source count mismatch: {filename}")
                if not raw_rows_match(session, source, batch_id, filename):
                    raise ValueError(f"Raw source rows mismatch: {filename}")
            profile_rows = session.scalars(select(ProfileSnapshot)).all()
            segment_rows = session.scalars(select(RFMLifecycleSnapshot)).all()
            keys = {(r.golden_customer_id, r.cutoff_at) for r in profile_rows}
            if (
                keys != {(r.golden_customer_id, r.cutoff_at) for r in segment_rows}
                or len(keys) != len(mapping)
                or len(profile_rows) != len(keys)
                or len(segment_rows) != len(keys)
                or {r.golden_customer_id for r in profile_rows} != set(mapping.values())
                or {r.identity_status for r in profile_rows + segment_rows}
                != {"PROVISIONAL"}
                or {r.identity_registry_version for r in profile_rows + segment_rows}
                != {version}
                or {r.source_batch_id for r in profile_rows + segment_rows}
                != {batch_id}
                or sum(r.source_identity_count for r in profile_rows) != len(mapping)
            ):
                raise ValueError("Snapshot readback keys/status mismatch")
        return {
            **published,
            "source_counts": counts,
            "mapped_sources": len(mapping),
            "zip_sha256": package_sha256,
            "readback_verified": True,
            "repeat_policy": "REJECT_NONEMPTY_BEFORE_WRITES",
        }
