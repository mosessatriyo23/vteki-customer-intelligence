"""Worker job: persist a Moses prediction artifact into the review tables.

Reads ``contract_manifest.json`` + ``records.jsonl`` from one directory under
the operator-configured ``PREDICTION_IMPORT_ROOT``, validates them with the
same pure validator as the HTTP import, and stores them as a
``pending_review`` run. It never schedules itself, never marks scores as
serving-ready and never approves usage; NBA still reads nothing from a run
that has not passed the (still undecided) usage approval.
"""

import json
import os
from pathlib import Path
from typing import Any

from api.config import (
    PREDICTION_IMPORT_MAX_ARTIFACT_BYTES,
    PREDICTION_IMPORT_MAX_MANIFEST_BYTES,
    PREDICTION_IMPORT_MAX_RECORDS,
)
from api.database import SessionLocal
from api.model_predictions import artifact_dir_allowed, persist_prediction_import
from api.models import BatchJob, User
from services.data.models.prediction_review import (
    ImportSizeLimitError,
    validate_prediction_import,
)

ALLOWED_ROLES = {"admin", "analyst"}
MAX_ARTIFACT_BYTES = PREDICTION_IMPORT_MAX_ARTIFACT_BYTES
MAX_MANIFEST_BYTES = PREDICTION_IMPORT_MAX_MANIFEST_BYTES
MAX_RECORDS = PREDICTION_IMPORT_MAX_RECORDS


def _artifact_dir(name: object) -> Path:
    root_value = os.getenv("PREDICTION_IMPORT_ROOT")
    if not root_value:
        raise ValueError("PREDICTION_IMPORT_ROOT is not configured")
    if not isinstance(name, str) or not artifact_dir_allowed(name):
        raise ValueError("artifact_dir is not an allowed directory name")
    root = Path(root_value).resolve()
    directory = (root / name).resolve()
    if (
        directory.parent != root
        or not directory.is_dir()
        or not artifact_dir_allowed(directory.name)
    ):
        raise ValueError("artifact_dir does not resolve to an allowed folder")
    return directory


def _read(directory: Path) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    manifest_path = (directory / "contract_manifest.json").resolve()
    records_path = (directory / "records.jsonl").resolve()
    if manifest_path.parent != directory or not manifest_path.is_file():
        raise ValueError("contract_manifest.json is missing from the artifact")
    if manifest_path.stat().st_size > MAX_MANIFEST_BYTES:
        raise ImportSizeLimitError("contract_manifest.json is too large to import")
    if records_path.parent != directory or not records_path.is_file():
        raise ValueError("records.jsonl is missing from the artifact")
    if records_path.stat().st_size > MAX_ARTIFACT_BYTES:
        raise ImportSizeLimitError("records.jsonl is too large to import")

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    records: list[dict[str, Any]] = []
    bytes_read = 0
    with records_path.open("r", encoding="utf-8") as handle:
        for line in handle:
            bytes_read += len(line.encode("utf-8"))
            if bytes_read > MAX_ARTIFACT_BYTES:
                raise ImportSizeLimitError("records.jsonl is too large to import")
            stripped = line.strip()
            if not stripped:
                continue
            if len(records) >= MAX_RECORDS:
                raise ImportSizeLimitError(
                    f"records.jsonl exceeds maximum of {MAX_RECORDS:,} records"
                )
            records.append(json.loads(stripped))
    return manifest, records


def prediction_import(payload: dict[str, Any]) -> dict[str, Any]:
    job_id = payload.get("batch_job_id")
    if isinstance(job_id, bool) or not isinstance(job_id, int):
        raise ValueError("prediction_import requires its batch_job_id")

    with SessionLocal.begin() as session:
        job = session.get(BatchJob, job_id)
        if job is None or job.kind != "prediction_import":
            raise ValueError("Prediction import job was not found")
        if job.payload != payload:
            raise ValueError("Job payload does not match the stored job")
        # The handler only receives the payload, so bind it to the job the
        # runner actually claimed: the bound job must be running, and no other
        # job (e.g. a copy posted through the generic /jobs API) may carry it.
        if job.status != "running":
            raise ValueError("Bound prediction import job is not running")
        copies = [
            other.id
            for other in session.query(BatchJob).filter(
                BatchJob.kind == "prediction_import",
                BatchJob.status.in_(("queued", "running", "cancel_requested")),
                BatchJob.id != job_id,
            )
            if (other.payload or {}).get("batch_job_id") == job_id
        ]
        if copies:
            raise ValueError("Payload is also claimed by another job; refused")
        creator = session.get(User, job.created_by) if job.created_by else None
        if creator is None or not ALLOWED_ROLES & {r.name for r in creator.roles}:
            raise ValueError("Job creator lacks an admin/analyst role")

        manifest, records = _read(_artifact_dir(payload.get("artifact_dir")))
        candidate = validate_prediction_import(
            manifest,
            records,
            max_records=MAX_RECORDS,
            max_manifest_bytes=MAX_MANIFEST_BYTES,
            max_records_bytes=MAX_ARTIFACT_BYTES,
        )
        run, created = persist_prediction_import(
            session,
            candidate,
            manifest,
            actor_id=creator.id,
            correlation_id=str(payload.get("correlation_id") or f"batch-job-{job_id}"),
            audit_details={"batch_job_id": job_id},
        )
        session.flush()
        return {
            "run_id": run.id,
            "already_imported": not created,
            "record_count": run.record_count,
            "review_status": run.review_status,
            "model_version": run.model_version,
            "producer_version": run.producer_version,
            "serving_ready": False,
        }
