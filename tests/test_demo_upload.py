"""Pinned browser upload: local SQLite only, no external database."""

import os
from pathlib import Path
from time import perf_counter

os.environ["DATABASE_URL"] = "sqlite://"

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import sessionmaker

from api import demo_upload
from api.database import SQLITE_SCHEMA_TRANSLATE_MAP, Base, get_db
from api.main import app
from api.models import (
    IngestionBatch,
    IngestionRawRow,
    ProfileSnapshot,
    Role,
    SourceIdentityMapping,
    User,
)
from api.security import create_access_token

PACKAGE = Path("fixtures/demo_packages/SINTETIS-demo100-20261205.zip").read_bytes()
PATH = "/dev/demo-upload"


@pytest.fixture
def env(monkeypatch, tmp_path):
    monkeypatch.setenv("VTEKI_ALLOW_SYNTHETIC_DEMO", "true")
    monkeypatch.delenv("APP_ENV", raising=False)
    monkeypatch.delenv("VERCEL_ENV", raising=False)
    monkeypatch.setattr("api.security._get_jwt_secret", lambda: "upload-test-key-" * 4)
    # Writer DB = the same database the app reads; only the login role differs.
    url = f"sqlite:///{(tmp_path / 'demo.db').as_posix()}"
    monkeypatch.setenv("VTEKI_DEMO_INGEST_DATABASE_URL", url)
    engine = create_engine(url).execution_options(
        schema_translate_map=SQLITE_SCHEMA_TRANSLATE_MAP
    )
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    headers = {}
    with factory.begin() as db:
        for role in ("admin", "analyst"):
            user = User(
                email=f"{role}@example.com",
                password_hash="unused",
                roles=[Role(name=role)],
            )
            db.add(user)
            db.flush()
            headers[role] = {
                "Authorization": f"Bearer {create_access_token(user)}",
                "Content-Type": "application/zip",
            }

    def override():
        with factory() as db:
            yield db

    app.dependency_overrides[get_db] = override
    app.state.audit_session_factory = factory
    with TestClient(app) as client:
        yield client, factory, headers
    app.dependency_overrides.clear()
    for cached in demo_upload._engines.values():
        cached.dispose()
    demo_upload._engines.clear()
    engine.dispose()


def post(env, stage="validate", data=PACKAGE, role="admin"):
    client, _, headers = env
    return client.post(
        PATH, params={"stage": stage}, content=data, headers=headers[role]
    )


def test_validate_counts_and_no_writes(env):
    response = post(env)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["counts"]["crm_customers.csv"] == 100
    assert body["cutoff_at"] == "2026-12-05T23:59:59+07:00"
    assert len(body["batch_id"]) == 64
    with env[1]() as db:
        assert db.scalar(select(func.count()).select_from(IngestionBatch)) == 0


@pytest.mark.parametrize(
    "data,code",
    [(b"wrong SHA", 400), (b"x" * (1024 * 1024 + 1), 413)],
    ids=["sha", "oversize"],
)
def test_bad_upload(env, data, code):
    assert post(env, data=data).status_code == code


def test_admin_only(env):
    assert post(env, role="analyst").status_code == 403


def test_gate_off(env, monkeypatch):
    monkeypatch.setenv("VTEKI_ALLOW_SYNTHETIC_DEMO", "false")
    monkeypatch.setenv("VTEKI_DEMO_SYNTHETIC_FEED", "false")
    assert post(env).status_code == 403


def test_sequence_and_repeats(env):
    assert post(env, "publish").status_code == 409
    for stage in ("ingest", "identity", "publish"):
        start = perf_counter()
        response = post(env, stage)
        print(f"{stage}: {perf_counter() - start:.3f}s")
        assert response.status_code == 200, response.text
        assert response.json()["status"] == "DONE"
        repeated = post(env, stage)
        assert repeated.status_code == 200, repeated.text
        assert repeated.json()["status"] == "ALREADY_DONE"
    with env[1]() as db:
        assert db.scalar(select(func.count()).select_from(SourceIdentityMapping)) == 100
        assert db.scalar(select(func.count()).select_from(ProfileSnapshot)) > 0


def test_publish_failure_rolls_back_both_consumers(env, monkeypatch):
    import services.data.customer360.publish as publisher
    from api.models import RFMLifecycleSnapshot

    assert post(env, "ingest").status_code == 200
    assert post(env, "identity").status_code == 200

    def fail(*args, **kwargs):
        raise ValueError("Injected failure after profiles")

    monkeypatch.setattr(publisher, "save_segmentation_snapshots", fail)
    assert post(env, "publish").status_code == 409
    with env[1]() as db:
        assert db.scalar(select(func.count()).select_from(ProfileSnapshot)) == 0
        assert db.scalar(select(func.count()).select_from(RFMLifecycleSnapshot)) == 0


def test_worker_runs_do_not_block_the_upload(env):
    """Compose starts the worker first; its run log is not foreign demo data."""
    from api.models import PipelineRun

    with env[1].begin() as db:
        db.add(PipelineRun(id="worker-started-first", status="completed"))
    for stage in ("ingest", "identity", "publish"):
        response = post(env, stage)
        assert response.status_code == 200, response.text


def test_foreign_state_rejected(env):
    with env[1].begin() as db:
        from api.models import RegistryVersion

        db.add(RegistryVersion(version_tag="foreign", algorithm="exact"))
    assert post(env, "ingest").status_code == 409


def test_writer_db_unset_returns_503(env, monkeypatch):
    monkeypatch.delenv("VTEKI_DEMO_INGEST_DATABASE_URL")
    response = post(env, "ingest")
    assert response.status_code == 503
    assert "VTEKI_DEMO_INGEST_DATABASE_URL" in response.json()["detail"]
    with env[1]() as db:
        assert db.scalar(select(func.count()).select_from(IngestionBatch)) == 0


def test_tampered_raw_payload_rejected_on_repeat(env):
    assert post(env, "ingest").status_code == 200
    with env[1].begin() as db:
        row = db.scalars(select(IngestionRawRow)).first()
        row.payload = {**row.payload, next(iter(row.payload)): "tampered"}
    assert post(env, "ingest").status_code == 409


def test_partial_identity_rejected(env):
    assert post(env, "ingest").status_code == 200
    assert post(env, "identity").status_code == 200
    with env[1].begin() as db:
        db.delete(db.scalars(select(SourceIdentityMapping)).first())
    assert post(env, "identity").status_code == 409
