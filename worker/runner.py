import logging
import os
import re
import time
from collections.abc import Callable
from datetime import datetime, timedelta, timezone
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from api.audit import record_audit_event
from api.database import SessionLocal
from api.models import BatchJob
from worker.scheduler import (
    JobCancelledError,
    _execute_handler_with_timeout,
    start_scheduler,
)
from worker.tasks import TASK_HANDLERS

logger = logging.getLogger(__name__)

TaskHandler = Callable[[dict], dict]
TaskExecutor = Callable[[TaskHandler, dict, int, Callable[[], bool]], dict]

JOB_LEASE_SECONDS = 60 * 60

_SECRET_PATTERN = re.compile(
    r"(?i)(password|passwd|token|secret|authorization|api[_-]?key|bearer|dsn|database_url)\s*[:=]\s*['\"]?[^\s,'\";]+"
)


def _new_diagnostic_id() -> str:
    return f"diag-{uuid4().hex[:16]}"


def _sanitize_log_message(message: str) -> str:
    return _SECRET_PATTERN.sub(r"\1=[REDACTED]", message)[:1000]


def _classify_worker_error(error: BaseException, *, unknown_kind: bool = False) -> str:
    if unknown_kind:
        return "WORKER_UNKNOWN_JOB_KIND"
    if isinstance(error, JobCancelledError):
        return "WORKER_JOB_CANCELLED"
    if isinstance(error, TimeoutError):
        return "WORKER_JOB_TIMEOUT"
    error_code = getattr(error, "error_code", None)
    if isinstance(error_code, str) and error_code:
        return error_code
    if isinstance(error, ValueError):
        return "WORKER_INVALID_JOB_INPUT"
    return "WORKER_JOB_FAILED"


def _format_worker_error(error_code: str, diagnostic_id: str) -> str:
    return f"{error_code} (diagnostic_id={diagnostic_id})"


def recover_expired_jobs(
    session_factory: sessionmaker[Session] = SessionLocal,
) -> int:
    """Recover jobs left running after their worker lease expires."""
    now = datetime.now(timezone.utc)
    recovered = 0

    with session_factory() as session:
        statement = (
            select(BatchJob)
            .where(
                BatchJob.status.in_(("running", "cancel_requested")),
                BatchJob.lease_until.is_not(None),
                BatchJob.lease_until <= now,
            )
            .order_by(BatchJob.lease_until, BatchJob.id)
            .with_for_update(skip_locked=True)
        )

        jobs = session.scalars(statement).all()

        for job in jobs:
            correlation_id = str(
                (job.payload or {}).get("correlation_id") or f"batch-job-{job.id}"
            )

            if job.status == "cancel_requested":
                job.status = "cancelled"
                event_type = "batch.cancelled"
            elif job.attempts >= job.max_attempts:
                job.status = "failed"
                event_type = "batch.failed"
            else:
                job.status = "queued"
                job.available_at = now + timedelta(seconds=min(2**job.attempts, 300))
                event_type = "batch.recovered"

            diagnostic_id = _new_diagnostic_id()
            error_code = (
                "WORKER_JOB_CANCELLED"
                if job.status == "cancelled"
                else "WORKER_LEASE_EXPIRED"
            )
            job.last_error = _format_worker_error(error_code, diagnostic_id)
            job.started_at = None
            job.lease_until = None
            job.claim_token = None

            logger.warning(
                "Recovered expired batch job id=%s kind=%s error_code=%s diagnostic_id=%s correlation_id=%s new_status=%s",
                job.id,
                job.kind,
                error_code,
                diagnostic_id,
                correlation_id,
                job.status,
            )

            record_audit_event(
                session,
                correlation_id=correlation_id,
                event_type=event_type,
                actor_id=job.created_by,
                entity_type="batch_job",
                entity_id=job.id,
                details={
                    "kind": job.kind,
                    "attempt": job.attempts,
                    "max_attempts": job.max_attempts,
                    "reason": "lease_expired",
                    "error_code": error_code,
                    "diagnostic_id": diagnostic_id,
                    "new_status": job.status,
                },
            )
            recovered += 1

        session.commit()

    if recovered:
        logger.warning("Recovered %s expired batch job(s)", recovered)

    return recovered


def process_one(
    session_factory: sessionmaker[Session] = SessionLocal,
    handlers: dict[str, TaskHandler] = TASK_HANDLERS,
    handler_executor: TaskExecutor = _execute_handler_with_timeout,
    job_timeout_seconds: int = JOB_LEASE_SECONDS,
) -> bool:
    """Process one queued job with a lease and a hard execution timeout."""
    if job_timeout_seconds <= 0:
        raise ValueError("job_timeout_seconds must be greater than zero")

    recover_expired_jobs(session_factory)

    now = datetime.now(timezone.utc)
    claim_token = str(uuid4())

    with session_factory() as session:
        statement = (
            select(BatchJob)
            .where(
                BatchJob.status == "queued",
                BatchJob.available_at <= now,
            )
            .order_by(BatchJob.created_at, BatchJob.id)
            .limit(1)
            .with_for_update(skip_locked=True)
        )

        job = session.scalar(statement)

        if job is None:
            return False

        job.status = "running"
        job.attempts += 1
        job.last_error = None
        job.started_at = now
        job.lease_until = now + timedelta(seconds=job_timeout_seconds)
        job.claim_token = claim_token

        job_id = job.id
        kind = job.kind
        payload = dict(job.payload or {})
        correlation_id = str(payload.get("correlation_id") or f"batch-job-{job_id}")
        actor_id = job.created_by
        attempt = job.attempts

        record_audit_event(
            session,
            correlation_id=correlation_id,
            event_type="batch.started",
            actor_id=actor_id,
            entity_type="batch_job",
            entity_id=job_id,
            details={
                "kind": kind,
                "attempt": attempt,
                "lease_seconds": job_timeout_seconds,
            },
        )

        session.commit()

    unknown_kind = False
    try:
        if kind not in handlers:
            unknown_kind = True
            raise KeyError(kind)
        handler = handlers[kind]

        def cancellation_requested() -> bool:
            with session_factory() as session:
                current = session.get(BatchJob, job_id)
                return (
                    current is None
                    or current.claim_token != claim_token
                    or current.status == "cancel_requested"
                )

        result = handler_executor(
            handler,
            payload,
            job_timeout_seconds,
            cancellation_requested,
        )

    except JobCancelledError as error:
        diagnostic_id = _new_diagnostic_id()
        error_code = _classify_worker_error(error)
        logger.info(
            "Batch job cancelled id=%s kind=%s error_code=%s diagnostic_id=%s correlation_id=%s",
            job_id,
            kind,
            error_code,
            diagnostic_id,
            correlation_id,
        )
        with session_factory() as session:
            job = session.get(BatchJob, job_id)
            if (
                job is not None
                and job.status == "cancel_requested"
                and job.claim_token == claim_token
            ):
                job.status = "cancelled"
                job.last_error = _format_worker_error(error_code, diagnostic_id)
                job.started_at = None
                job.lease_until = None
                job.claim_token = None
                record_audit_event(
                    session,
                    correlation_id=correlation_id,
                    event_type="batch.cancelled",
                    actor_id=job.created_by,
                    entity_type="batch_job",
                    entity_id=job_id,
                    details={
                        "kind": kind,
                        "attempt": job.attempts,
                        "error_code": error_code,
                        "diagnostic_id": diagnostic_id,
                    },
                )
                session.commit()
        return True
    except Exception as error:
        diagnostic_id = _new_diagnostic_id()
        error_code = _classify_worker_error(error, unknown_kind=unknown_kind)
        logger.error(
            "Batch job failed id=%s kind=%s error_code=%s diagnostic_id=%s correlation_id=%s error_type=%s detail=%s",
            job_id,
            kind,
            error_code,
            diagnostic_id,
            correlation_id,
            type(error).__name__,
            _sanitize_log_message(str(error)),
        )

        with session_factory() as session:
            job = session.get(BatchJob, job_id)

            # A worker whose claim has expired must not overwrite a newer attempt.
            if (
                job is not None
                and job.status in {"running", "cancel_requested"}
                and job.claim_token == claim_token
            ):
                effective_code = (
                    "WORKER_JOB_CANCELLED"
                    if job.status == "cancel_requested"
                    else error_code
                )
                job.last_error = _format_worker_error(effective_code, diagnostic_id)
                job.started_at = None
                job.lease_until = None
                job.claim_token = None

                if job.status == "cancel_requested":
                    job.status = "cancelled"
                    event_type = "batch.cancelled"
                elif job.attempts >= job.max_attempts:
                    job.status = "failed"
                    event_type = "batch.failed"
                else:
                    job.status = "queued"
                    job.available_at = datetime.now(timezone.utc) + timedelta(
                        seconds=min(2**job.attempts, 300)
                    )
                    event_type = "batch.retry_scheduled"

                record_audit_event(
                    session,
                    correlation_id=correlation_id,
                    event_type=event_type,
                    actor_id=job.created_by,
                    entity_type="batch_job",
                    entity_id=job_id,
                    details={
                        "kind": kind,
                        "attempt": job.attempts,
                        "error_code": effective_code,
                        "diagnostic_id": diagnostic_id,
                        "error": job.last_error,
                    },
                )

                session.commit()

        return True

    with session_factory() as session:
        job = session.get(BatchJob, job_id)

        # Only the worker holding the current claim may complete the job.
        if (
            job is not None
            and job.status in {"running", "cancel_requested"}
            and job.claim_token == claim_token
        ):
            cancelled = job.status == "cancel_requested"
            cancel_diag_id = _new_diagnostic_id() if cancelled else None
            job.result = None if cancelled else result
            job.status = "cancelled" if cancelled else "completed"
            job.last_error = (
                _format_worker_error("WORKER_JOB_CANCELLED", cancel_diag_id)
                if cancelled and cancel_diag_id
                else None
            )
            job.started_at = None
            job.lease_until = None
            job.claim_token = None

            record_audit_event(
                session,
                correlation_id=correlation_id,
                event_type="batch.cancelled" if cancelled else "batch.completed",
                actor_id=job.created_by,
                entity_type="batch_job",
                entity_id=job_id,
                details={
                    "kind": kind,
                    **(
                        {
                            "error_code": "WORKER_JOB_CANCELLED",
                            "diagnostic_id": cancel_diag_id,
                        }
                        if cancelled
                        else {"result": result}
                    ),
                },
            )

            session.commit()

    return True


def run_worker(poll_seconds: float = 2.0) -> None:
    scheduler = start_scheduler(int(os.getenv("PIPELINE_INTERVAL_MINUTES", "15")))

    try:
        while True:
            if not process_one():
                time.sleep(poll_seconds)
    finally:
        scheduler.shutdown(wait=False)
