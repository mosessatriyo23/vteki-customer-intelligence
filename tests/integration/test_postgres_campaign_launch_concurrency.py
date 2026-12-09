from __future__ import annotations

import os
import threading
from datetime import datetime, timezone
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from api.campaigns import launch_campaign
from api.models import (
    AuditEvent,
    BatchJob,
    Campaign,
    CampaignMessageVersion,
    Role,
    User,
)
from api.security import hash_password


def _pg_url() -> str:
    url = os.getenv("VTEKI_TEST_POSTGRES_URL") or os.getenv("DATABASE_URL") or ""
    if not url.startswith("postgresql"):
        pytest.skip("PostgreSQL concurrency test requires VTEKI_TEST_POSTGRES_URL")
    return url


def test_concurrent_campaign_launch_locked_in_postgresql():
    """Two concurrent launches on PostgreSQL must allow only 1 success and 1 409."""
    engine = create_engine(_pg_url(), pool_pre_ping=True)
    SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

    unique = uuid4().hex[:10]
    corr_id = f"pg-concurrent-launch-{unique}"

    with SessionLocal() as db:
        role = db.scalar(select(Role).where(Role.name == "admin"))
        if role is None:
            role = Role(name="admin")
            db.add(role)
            db.flush()
        actor = User(
            email=f"pg.conc.{unique}@example.com",
            password_hash=hash_password("PgConcPass123!"),
            roles=[role],
        )
        db.add(actor)
        db.flush()
        campaign = Campaign(
            name=f"Concurrent Launch {unique}",
            target_segment="VIP",
            channel="email_sim",
            message_draft="Approved draft",
            status="Approved",
            correlation_id=corr_id,
            created_by=actor.id,
        )
        db.add(campaign)
        db.flush()
        # Launch requires the latest message version to be APPROVED (Item #4).
        db.add(
            CampaignMessageVersion(
                campaign_id=campaign.id,
                version_no=1,
                source="MANUAL",
                channel="email_sim",
                body="Approved draft",
                status="APPROVED",
                created_by=actor.id,
                reviewed_by=actor.id,
                reviewed_at=datetime.now(timezone.utc),
                correlation_id=corr_id,
            )
        )
        db.commit()
        campaign_id = campaign.id
        actor_id = actor.id

    barrier = threading.Barrier(2)
    outcomes: list[tuple[str, int]] = []
    outcomes_lock = threading.Lock()

    def worker_launch(idx: int) -> None:
        session = SessionLocal()
        try:
            actor_obj = session.get(User, actor_id)
            assert actor_obj is not None
            fake_req = SimpleNamespace(
                state=SimpleNamespace(
                    request_id=f"req-pg-conc-{idx}-{unique}",
                    correlation_id=corr_id,
                )
            )
            barrier.wait(timeout=10)
            result = launch_campaign(
                campaign_id=campaign_id,
                request=fake_req,  # type: ignore[arg-type]
                db=session,
                actor=actor_obj,
            )
            with outcomes_lock:
                outcomes.append(("ok", int(result["batch_job_id"])))
        except HTTPException as exc:
            session.rollback()
            with outcomes_lock:
                outcomes.append(("http_error", exc.status_code))
        finally:
            session.close()

    t1 = threading.Thread(target=worker_launch, args=(1,))
    t2 = threading.Thread(target=worker_launch, args=(2,))
    t1.start()
    t2.start()
    t1.join(timeout=20)
    t2.join(timeout=20)

    assert len(outcomes) == 2
    successes = [o for o in outcomes if o[0] == "ok"]
    conflicts = [o for o in outcomes if o == ("http_error", 409)]
    assert len(successes) == 1, f"Expected exactly 1 launch success, got {outcomes}"
    assert len(conflicts) == 1, f"Expected exactly 1 409 conflict, got {outcomes}"

    with SessionLocal() as db:
        campaign = db.get(Campaign, campaign_id)
        assert campaign is not None
        assert campaign.status == "Active"
        assert campaign.execution_job_id == successes[0][1]

        jobs = db.scalars(
            select(BatchJob).where(BatchJob.kind == "campaign_execution")
        ).all()
        matching_jobs = [
            j for j in jobs if (j.payload or {}).get("campaign_id") == campaign_id
        ]
        assert len(matching_jobs) == 1

        audits = db.scalars(
            select(AuditEvent).where(
                AuditEvent.correlation_id == corr_id,
                AuditEvent.event_type == "campaign.launched",
            )
        ).all()
        assert len(audits) == 1
        assert audits[0].request_id != corr_id

    engine.dispose()
