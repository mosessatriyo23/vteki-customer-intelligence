"""Offline SQL regression tests, not PostgreSQL acceptance.

SQLite executes the preflight predicate against a minimal catalog stand-in.
Real PostgreSQL migration/trigger/MVCC behavior remains covered only in CI.
"""

from datetime import datetime, timezone
from types import SimpleNamespace

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session

from scripts import run_synthetic_isolated_publish as runner


@pytest.fixture
def preflight(monkeypatch):
    engine = create_engine("sqlite://")
    connection = engine.connect()
    connection.execute(text("ATTACH DATABASE ':memory:' AS identity"))
    connection.execute(text("ATTACH DATABASE ':memory:' AS pg_catalog"))
    connection.connection.create_function("to_regclass", 1, lambda name: 42)
    connection.execute(
        text(
            "CREATE TABLE identity.identity_history_coverage "
            "(singleton_id INTEGER, coverage_started_at TIMESTAMP, "
            "recorded_at TIMESTAMP, xmin INTEGER)"
        )
    )
    connection.execute(
        text(
            "CREATE TABLE pg_catalog.pg_trigger "
            "(tgrelid INTEGER, tgname TEXT, xmin INTEGER)"
        )
    )
    connection.execute(
        text("INSERT INTO pg_catalog.pg_trigger VALUES (42, 'enforce_append_only', 23)")
    )
    session = Session(bind=connection)
    real_scalar = connection.scalar

    def scalar(statement):
        # All other operational tables are empty unless explicitly populated.
        table = statement.get_final_froms()[0]
        if table.fullname == "identity.identity_history_coverage":
            return real_scalar(statement)
        return 1 if table.fullname in populated else None

    populated = set()
    monkeypatch.setattr(session, "scalar", scalar)
    real_bind = session.get_bind

    def bind(*args, **kwargs):
        if not args and not kwargs:
            return SimpleNamespace(dialect=SimpleNamespace(name="postgresql"))
        return real_bind(*args, **kwargs)

    monkeypatch.setattr(session, "get_bind", bind)

    class PreflightPassed(Exception):
        pass

    def stop_before_writes(*args):
        raise PreflightPassed

    monkeypatch.setattr(runner, "extract_source_package", stop_before_writes)

    def check(
        *,
        xmin=23,
        singleton_id=1,
        coverage=None,
        recorded=None,
        operational=None,
        witness=True,
    ):
        now = datetime(2026, 12, 3, tzinfo=timezone.utc)
        connection.execute(
            text(
                "INSERT INTO identity.identity_history_coverage VALUES "
                "(:singleton, :coverage, :recorded, :xmin)"
            ),
            dict(
                singleton=singleton_id,
                coverage=coverage or now,
                recorded=recorded or now,
                xmin=xmin,
            ),
        )
        if not witness:
            connection.execute(text("DELETE FROM pg_catalog.pg_trigger"))
        if operational:
            populated.add(operational)
        runner.run(lambda: session, isolated_database=True)

    yield check, PreflightPassed
    session.close()
    connection.close()
    engine.dispose()


def test_migration_metadata_seed_allows_preflight(preflight):
    check, passed = preflight
    # clock_timestamp() is evaluated twice; equality is not required.
    with pytest.raises(passed):
        check(recorded=datetime(2026, 12, 3, 0, 0, 0, 1, tzinfo=timezone.utc))


@pytest.mark.parametrize("xmin", [24, 25])
def test_modified_or_reinserted_coverage_claim_rejected(preflight, xmin):
    check, _ = preflight
    with pytest.raises(ValueError, match="EMPTY.*identity_history_coverage"):
        check(xmin=xmin)


def test_missing_migration_witness_rejected(preflight):
    check, _ = preflight
    with pytest.raises(ValueError, match="EMPTY.*identity_history_coverage"):
        check(witness=False)


def test_future_coverage_claim_rejected(preflight):
    check, _ = preflight
    with pytest.raises(ValueError, match="EMPTY.*identity_history_coverage"):
        check(coverage=datetime(2027, 1, 1, tzinfo=timezone.utc))


def test_nondefault_singleton_rejected(preflight):
    check, _ = preflight
    with pytest.raises(ValueError, match="EMPTY.*identity_history_coverage"):
        check(singleton_id=2)


@pytest.mark.parametrize(
    "operational",
    [
        "identity.identity_mapping_history",
        "identity.source_identity_mapping",
        "identity.golden_customers",
        "stg.ingestion_batches",
        "source.crm_customers",
        "customer360.profile_snapshots",
        "segmentation.rfm_lifecycle_snapshots",
        "identity.registry_versions",
        "identity.match_decisions",
        "identity.review_queue",
        "identity.review_audit_log",
        "identity.review_decision_history",
        "source.transaction_event_history",
        "source.business_event_history",
        "stg.ingestion_raw_rows",
    ],
)
def test_migration_seed_does_not_allow_operational_data(preflight, operational):
    check, _ = preflight
    with pytest.raises(ValueError, match="Requires EMPTY"):
        check(operational=operational)
