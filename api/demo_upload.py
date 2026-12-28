"""Admin-only pinned synthetic import; each request carries its own ZIP."""

import csv
import json
import os
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Literal, NoReturn

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import create_engine, func, select, text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import NullPool
from starlette.concurrency import run_in_threadpool
from starlette.requests import Request

from api.config import _normalize_database_url
from api.database import SQLITE_SCHEMA_TRANSLATE_MAP, Base
from api.models import (
    GoldenCustomer,
    IngestionBatch,
    IngestionRawRow,
    ProfileSnapshot,
    RFMLifecycleSnapshot,
    SourceIdentityMapping,
    User,
)
from api.security import require_roles
from api.synthetic_feed import synthetic_feed_enabled
from scripts.run_synthetic_isolated_publish import (
    KNOWN_PACKAGES,
    extract_source_package,
    raw_rows_match,
)
from services.data.customer360.profile import build_profiles
from services.data.customer360.publish import publish_serving_snapshots
from services.data.identity.cli import MAPPING_FIELDS
from services.data.identity.cli import run as resolve_bundle
from services.data.identity.registry import PersistentIdentityRegistry
from services.data.identity.resolver import resolve_csv
from services.data.ingestion.pg_loader import PostgresIngestionLoader
from services.data.ingestion.source_tables import SOURCE_TABLES
from services.data.ingestion.validator import BatchValidator
from services.data.segmentation.snapshot import build_segments

router = APIRouter(prefix="/dev/demo-upload", tags=["synthetic demo"])
PACKAGE_NAME = "SINTETIS-demo100-20261205.zip"
MAX_UPLOAD_BYTES = 1024 * 1024
Stage = Literal["validate", "ingest", "identity", "publish"]
WRITER_ENV = "VTEKI_DEMO_INGEST_DATABASE_URL"
_engines: dict[str, Engine] = {}
# The worker logs its own runs here on a timer; they are not imported data.
WORKER_LOG_TABLE = "stg.pipeline_runs"


def _writer_engine() -> Engine:
    """Demo writer login; the runtime role cannot touch raw/identity/snapshots."""
    raw = os.getenv(WRITER_ENV)
    if not raw:
        raise HTTPException(503, f"Demo import disabled: {WRITER_ENV} is not set")
    url = _normalize_database_url(raw)
    if url not in _engines:
        # A dedicated low-volume writer must not retain idle serverless slots.
        engine = create_engine(
            url,
            poolclass=NullPool,
            pool_pre_ping=True,
            connect_args={} if url.startswith("sqlite") else {"connect_timeout": 10},
        )
        if url.startswith("sqlite"):
            engine = engine.execution_options(
                schema_translate_map=SQLITE_SCHEMA_TRANSLATE_MAP
            )
        _engines[url] = engine
    return _engines[url]


def _moment(value: datetime) -> datetime:
    """Jakarta wall time: SQLite drops the +07:00 offset, PostgreSQL keeps it."""
    if value.tzinfo is None:
        return value
    return value.astimezone(timezone(timedelta(hours=7))).replace(tzinfo=None)


def _conflict() -> NoReturn:
    raise HTTPException(409, "Demo state conflicts; manual investigation required")


def _scope(db: Session, batch_id: str, version: str) -> None:
    """Allow empty schemas or this exact import, never mix demo and other data."""
    for table in Base.metadata.sorted_tables:
        if table.schema not in {
            "stg",
            "source",
            "identity",
            "customer360",
            "segmentation",
        }:
            continue
        if table.fullname == WORKER_LOG_TABLE:
            continue
        probe = select(table).limit(1)
        if table.fullname == "identity.identity_history_coverage":
            if db.get_bind().dialect.name != "postgresql":
                continue  # SQLite has no migration catalog witness.
            probe = probe.where(
                text(
                    "NOT EXISTS (SELECT 1 FROM pg_catalog.pg_trigger "
                    "WHERE tgrelid = to_regclass('identity.identity_history_coverage') "
                    "AND tgname = 'enforce_append_only' "
                    "AND pg_trigger.xmin = identity.identity_history_coverage.xmin "
                    "AND singleton_id = 1 AND coverage_started_at <= recorded_at)"
                )
            )
        elif "source_batch_id" in table.c:
            probe = probe.where(table.c.source_batch_id != batch_id)
        elif "first_source_batch_id" in table.c:
            probe = probe.where(table.c.first_source_batch_id != batch_id)
        elif "batch_id" in table.c:
            probe = probe.where(table.c.batch_id != batch_id)
        elif table.fullname == "identity.registry_versions":
            probe = probe.where(table.c.version_tag != version)
        if db.scalar(probe) is not None:
            _conflict()


def _state(
    db: Session, source: Path, batch_id: str, version: str, manifest: dict, cutoff
) -> dict:
    _scope(db, batch_id, version)
    batch = db.get(IngestionBatch, batch_id)
    mappings = list(db.scalars(select(SourceIdentityMapping)))
    goldens = list(db.scalars(select(GoldenCustomer)))
    profiles = list(db.scalars(select(ProfileSnapshot)))
    segments = list(db.scalars(select(RFMLifecycleSnapshot)))
    if batch is None:
        # Same-batch orphan rows are not proof of a completed stage.
        for table in Base.metadata.sorted_tables:
            if table.schema in {
                "source",
                "identity",
                "customer360",
                "segmentation",
                "stg",
            } and table.fullname not in {
                "identity.identity_history_coverage",
                WORKER_LOG_TABLE,
            }:
                if db.scalar(select(table).limit(1)) is not None:
                    _conflict()
        return {"ingest": False, "identity": False, "publish": False}
    if (
        batch.status != "PUBLISHED"
        or batch.published_at is None
        or batch.table_checksums != manifest["tables"]
        or batch.manifest_payload != manifest
    ):
        _conflict()
    for filename, meta in manifest["tables"].items():
        table = SOURCE_TABLES[filename.removesuffix(".csv")]
        if db.scalar(select(func.count()).select_from(table)) != meta["row_count"]:
            _conflict()
        if db.scalar(
            select(func.count())
            .select_from(IngestionRawRow)
            .where(IngestionRawRow.table_name == filename)
        ) != meta["row_count"] or not raw_rows_match(db, source, batch_id, filename):
            _conflict()
    identity = bool(mappings)
    if identity:
        expected = set(
            db.scalars(
                select(IngestionRawRow.source_id).where(
                    IngestionRawRow.table_name == "crm_customers.csv"
                )
            )
        )
        if (
            len(mappings) != 100
            or {r.source_customer_id for r in mappings} != expected
            or {r.registry_version for r in mappings} != {version}
            or {r.status for r in goldens} != {"PROVISIONAL"}
            or {r.golden_customer_id for r in mappings}
            != {r.golden_customer_id for r in goldens}
        ):
            _conflict()
    elif goldens or profiles or segments:
        _conflict()
    published = bool(profiles or segments)
    if published:
        expected_keys = {(r.golden_customer_id, _moment(cutoff)) for r in goldens}
        for rows in (profiles, segments):
            keys = {(r.golden_customer_id, _moment(r.cutoff_at)) for r in rows}
            if (
                keys != expected_keys
                or len(rows) != len(keys)
                or {r.identity_status for r in rows} != {"PROVISIONAL"}
                or {r.identity_registry_version for r in rows} != {version}
            ):
                _conflict()
        if sum(r.source_identity_count for r in profiles) != 100:
            _conflict()
    return {"ingest": True, "identity": identity, "publish": published}


def _process(data: bytes, stage: Stage, db: Session) -> dict:
    digest, cutoff = KNOWN_PACKAGES[PACKAGE_NAME]
    with tempfile.TemporaryDirectory(prefix="demo-upload-") as temp:
        root = Path(temp)
        archive = root / PACKAGE_NAME
        archive.write_bytes(data)
        try:
            source = extract_source_package(archive, root / "source", digest)
        except ValueError as exc:
            raise HTTPException(
                400, "Only the pinned SINTETIS-demo100-20261205.zip is accepted"
            ) from exc
        report = BatchValidator().validate(source)
        if not report.valid or report.row_counts.get("crm_customers.csv") != 100:
            # No examples, row values, or validator text cross this boundary.
            raise HTTPException(400, "Pinned demo source validation failed")
        manifest = json.loads(
            (source / "generation_manifest.json").read_text(encoding="utf-8")
        )
        batch_id = PostgresIngestionLoader.compute_batch_id(manifest)
        version = "synthetic-demo100-" + batch_id[:16]
        response = {
            "stage": stage,
            "status": "DONE",
            "batch_id": batch_id,
            "cutoff_at": cutoff.isoformat(),
            "counts": report.row_counts,
            "synthetic": True,
            "identity_status": "PROVISIONAL",
        }
        if stage == "validate":
            return response
        # One connection, one outer transaction: helper commits join it. Fits the
        # serverless pool_size=1; lock spans readback and both snapshot consumers.
        if db.get_bind().dialect.name == "postgresql":
            db.execute(
                text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
                {"key": "synthetic-demo-upload"},
            )
        factory = sessionmaker(bind=db.connection(), expire_on_commit=False)
        state = _state(db, source, batch_id, version, manifest, cutoff)
        if state[stage]:
            return {**response, "status": "ALREADY_DONE", "stages": state}
        if stage == "ingest":
            loaded = PostgresIngestionLoader(factory).ingest(source)
            if loaded["status"] not in {"LOADED", "ALREADY_LOADED"}:
                _conflict()
        elif stage == "identity":
            if not state["ingest"]:
                _conflict()
            result = resolve_csv(source / "crm_customers.csv", synthetic_aliases=True)
            if any(row["decision"] == "REVIEW" for row in result["decisions"]):
                _conflict()
            with factory() as session:
                PersistentIdentityRegistry(session).apply_resolution_batch(
                    batch_id, version, result
                )
        else:
            if not state["identity"]:
                _conflict()
            mapping = PersistentIdentityRegistry(db).get_existing_mapping()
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
            with (resolution / "mapping.csv").open(
                newline="", encoding="utf-8"
            ) as stream:
                rebuilt = {
                    r["source_customer_id"]: r["golden_customer_id"]
                    for r in csv.DictReader(stream)
                }
            if rebuilt != mapping:
                _conflict()
            profiles = build_profiles(
                source, resolution, cutoff, identity_mapping=mapping
            )
            segments = build_segments(source, resolution, cutoff)
            if {r["identity_status"] for r in profiles + segments} != {"PROVISIONAL"}:
                _conflict()
            publish_serving_snapshots(
                factory,
                profiles=profiles,
                segments=segments,
                batch_id=batch_id,
                registry_version=version,
            )
        db.expire_all()
        state = _state(db, source, batch_id, version, manifest, cutoff)
        if not state[stage]:
            _conflict()
        db.commit()
        return {**response, "stages": state}


@router.post("")
async def upload_demo(
    request: Request,
    stage: Stage,
    _: User = Depends(require_roles("admin")),  # auth via runtime get_db
) -> dict:
    if not synthetic_feed_enabled():
        raise HTTPException(403, "Synthetic demo feed is disabled")
    writer = _writer_engine()  # 503 before any body read or writer DB touch
    data = bytearray()
    async for chunk in request.stream():
        if len(data) + len(chunk) > MAX_UPLOAD_BYTES:
            raise HTTPException(413, "Demo ZIP exceeds 1 MiB")
        data.extend(chunk)
    return await run_in_threadpool(_run, writer, bytes(data), stage)


def _run(writer: Engine, data: bytes, stage: Stage) -> dict:
    with Session(writer, autoflush=False, expire_on_commit=False) as db:
        try:
            return _process(data, stage, db)
        except (ValueError, IntegrityError) as exc:
            db.rollback()
            raise HTTPException(
                409, "Demo stage conflicts; manual investigation required"
            ) from exc
