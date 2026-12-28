"""GET /forecasts/revenue: rows loaded ONLY from the delivered generator ZIP.

Expected values are recomputed in the test from the ZIP (independent of the API code);
no business numbers are hardcoded.
"""

import csv
import io
import json
import os
import zipfile
from collections import defaultdict
from datetime import date, datetime
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, delete, select, update
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

os.environ.setdefault("DATABASE_URL", "sqlite://")

from api.database import SQLITE_SCHEMA_TRANSLATE_MAP, Base, get_db
from api.main import app
from api.models import IngestionBatch
from api.security import get_current_user
from api.source_forecast_scope import ALLOWLIST_ENV, DEFAULT_APPROVED_BATCH_ID
from services.data.ingestion.pg_loader import PostgresIngestionLoader, _typed_value
from services.data.ingestion.source_tables import SOURCE_TABLES

ZIP = (
    Path(__file__).resolve().parents[2]
    / "fixtures/demo_packages/SINTETIS-demo100-20261205.zip"
)
TX = SOURCE_TABLES["transactions"]
FP = (
    "source_customer_ref",
    "source_system",
    "branch_code",
    "channel_code",
    "transaction_datetime",
    "gross_amount",
    "discount_amount",
    "net_amount",
    "status",
)


def _read_zip():
    with zipfile.ZipFile(ZIP) as archive:
        manifest = json.loads(archive.read("package/generation_manifest.json"))
        rows = list(
            csv.DictReader(io.TextIOWrapper(archive.open("package/transactions.csv")))
        )
    return manifest, rows


def _expected_monthly(rows):
    """Independent re-derivation: qualifying, deduplicated actual_revenue per month."""
    seen, monthly = set(), defaultdict(int)
    for row in rows:
        if not row["source_customer_ref"] or row["status"] not in {
            "COMPLETED",
            "PARTIAL_REFUND",
        }:
            continue
        key = tuple(row[f] for f in FP)
        if key in seen:
            continue
        seen.add(key)
        monthly[row["transaction_datetime"][:7]] += int(row["actual_revenue"])
    return monthly, len(seen)


@pytest.fixture()
def dataset():
    return _read_zip()


@pytest.fixture()
def api(dataset, monkeypatch):
    monkeypatch.delenv(ALLOWLIST_ENV, raising=False)
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
        execution_options={"schema_translate_map": SQLITE_SCHEMA_TRANSLATE_MAP},
    )
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine)
    manifest, rows = dataset
    batch_id = PostgresIngestionLoader.compute_batch_id(manifest)
    now = datetime.now()
    with factory.begin() as db:
        db.add(
            IngestionBatch(
                batch_id=batch_id,
                schema_version=manifest["schema_version"],
                seed=manifest["seed"],
                as_of_date=date.fromisoformat(manifest["as_of_date"]),
                manifest_payload=manifest,
                table_checksums=manifest["tables"],
                status="PUBLISHED",
                published_at=now,
                row_counts={"transactions.csv": len(rows)},
            )
        )
        db.flush()
        db.execute(
            TX.insert(),
            [
                {
                    **{
                        c.name: _typed_value(row[c.name], c, "transactions")
                        for c in TX.columns
                        if c.name in row
                    },
                    "source_batch_id": batch_id,
                    "created_at": now,
                }
                for row in rows
            ],
        )

    def get_session():
        with factory() as db:
            yield db

    app.state.audit_session_factory = factory
    app.dependency_overrides[get_db] = get_session
    app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(
        roles=[SimpleNamespace(name="analyst")]
    )
    try:
        yield TestClient(app), factory, batch_id
    finally:
        app.dependency_overrides.clear()
        del app.state.audit_session_factory
        engine.dispose()


def _get(client, batch, **params):
    return client.get("/forecasts/revenue", params={"source_batch_id": batch, **params})


def test_runtime_grants_match_columns_read():
    import re

    from api.source_revenue import BATCH_COLUMNS, TRANSACTION_COLUMNS

    sql = (ZIP.parents[2] / "scripts/runtime_roles.sql").read_text(encoding="utf-8")
    for table, columns in (
        ("source.transactions", TRANSACTION_COLUMNS),
        ("stg.ingestion_batches", BATCH_COLUMNS),
    ):
        match = re.search(
            r"GRANT SELECT \(([^)]+)\)\s+ON "
            + re.escape(table)
            + r" TO vteki_api_runtime;",
            sql,
        )
        assert match, table
        assert set(match[1].replace(",", " ").split()) == set(columns)
        assert not re.search(r"GRANT [A-Z, ]+ ON " + re.escape(table) + r"\b", sql)
    # Ingestion status only counts raw rows per table; the payload stays unreadable.
    assert re.findall(
        r"GRANT ([^;]+?)\s+ON stg\.ingestion_raw_rows TO vteki_api_runtime;", sql
    ) == ["SELECT (batch_id, table_name)"]


def test_default_allowlist_is_the_generator_zip_batch(dataset):
    manifest, rows = dataset
    assert (
        PostgresIngestionLoader.compute_batch_id(manifest) == DEFAULT_APPROVED_BATCH_ID
    )
    assert len(rows) == manifest["tables"]["transactions.csv"]["row_count"]


def test_history_matches_zip_and_partial_month_is_excluded(api, dataset):
    client, factory, batch = api
    _, rows = dataset
    expected, qualifying = _expected_monthly(rows)
    with factory() as db:
        before = len(db.execute(select(TX)).all())
    response = _get(client, batch)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["label"] == "FORECAST_ESTIMATE"
    assert body["scope"] == "COMPANY"
    assert body["source"]["source_batch_id"] == batch
    assert body["source"]["rows_read"] == len(rows)
    assert body["source"]["qualifying_transactions"] == qualifying
    history = {h["month"]: h for h in body["monthly_history"]}
    first, last = body["monthly_history"][0], body["monthly_history"][-1]
    # Observation window starts and ends mid-month -> both edges are PARTIAL.
    assert first["observation_status"] == last["observation_status"] == "PARTIAL"
    for month, h in history.items():
        # Months without qualifying rows are null (unknown), never zero.
        assert h["revenue"] == expected.get(month)
        if h["observation_status"] == "NO_DATA":
            assert month not in expected
    assert sum(h["revenue"] or 0 for h in body["monthly_history"]) == sum(
        expected.values()
    )
    assert body["input_window"]["to"] < last["month"]
    with factory() as db:
        assert len(db.execute(select(TX)).all()) == before  # read-only


def test_method_selection_and_projection_follow_backtest(api, dataset):
    client, _, batch = api
    _, rows = dataset
    expected, _ = _expected_monthly(rows)
    body = _get(client, batch).json()
    metrics = {m["method"]: m for m in body["backtest"]["metrics"]}
    assert set(metrics) == {"seasonal_naive", "moving_average_3"}
    chosen = (
        "moving_average_3"
        if metrics["moving_average_3"]["mae"] < metrics["seasonal_naive"]["mae"]
        else "seasonal_naive"
    )
    assert body["method"] == chosen
    used = body["input_window"]["months_used"]
    points = [p["point_forecast"] for p in body["projections"]]
    if chosen == "moving_average_3":
        assert len(used) == 3
        assert points == pytest.approx([sum(expected[m] for m in used) / 3] * 3)
    else:
        assert points == pytest.approx([expected[m] for m in used])
    spread = metrics[chosen]["max_abs_error"]
    for p in body["projections"]:
        assert p["interval_high"] == pytest.approx(p["point_forecast"] + spread)
        assert p["interval_low"] == pytest.approx(max(0, p["point_forecast"] - spread))
    assert [p["horizon"] for p in body["projections"]] == [1, 2, 3]
    assert body["projections"][0]["month"] > body["input_window"]["to"]
    assert body["scenario"] is None
    # No identity mapping is seeded: every qualifying rupiah is UNMAPPED, none dropped.
    segments = body["segments"]
    assert segments["status"] == "AVAILABLE" and segments["items"] == []
    assert segments["unmapped_revenue"] == sum(expected.values())
    assert segments["reconciliation"]["matches_company_total"] is True
    assert any("bukan laba" in line for line in body["limitations"])


def test_regeneration_is_reproducible(api):
    client, _, batch = api
    assert _get(client, batch).json() == _get(client, batch).json()


def test_horizon_limits(api):
    client, _, batch = api
    assert len(_get(client, batch, horizon_months=1).json()["projections"]) == 1
    assert _get(client, batch, horizon_months=4).status_code == 422
    assert _get(client, batch, horizon_months=0).status_code == 422
    assert client.get("/forecasts/revenue").status_code == 422


def test_batch_not_on_allowlist_is_rejected_before_reading(api, monkeypatch):
    client, factory, batch = api
    other = "0" * 64
    assert _get(client, other).status_code == 404
    # A real, PUBLISHED batch that is removed from the allowlist is also rejected.
    monkeypatch.setenv(ALLOWLIST_ENV, other)
    response = _get(client, batch)
    assert response.status_code == 404
    assert "allowlist" in response.json()["detail"]
    # Malformed configuration disables the endpoint rather than widening it.
    monkeypatch.setenv(ALLOWLIST_ENV, "not-a-batch")
    assert _get(client, batch).status_code == 404
    monkeypatch.setenv(ALLOWLIST_ENV, f"{other},{batch}")
    assert _get(client, batch).status_code == 200


@pytest.mark.parametrize(
    "role,status",
    [
        ("admin", 200),
        ("analyst", 200),
        ("campaign_manager", 200),
        ("operator", 403),
    ],
)
def test_roles(api, role, status):
    client, _, batch = api
    app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(
        roles=[SimpleNamespace(name=role)]
    )
    assert _get(client, batch).status_code == status


def test_unauthenticated(api):
    client, _, batch = api
    del app.dependency_overrides[get_current_user]
    assert _get(client, batch).status_code == 401


def test_insufficient_history_when_prior_year_months_are_missing(api, dataset):
    """Delete the year-ago months seasonal naive needs: no zero-fill, honest 409."""
    client, factory, batch = api
    body = _get(client, batch).json()
    year_ago = {
        f"{int(p['month'][:4]) - 1}{p['month'][4:]}" for p in body["projections"]
    }
    with factory.begin() as db:
        ids = [
            r[0]
            for r in db.execute(
                select(TX.c.source_transaction_id, TX.c.transaction_datetime)
            )
            if r[1].strftime("%Y-%m") in year_ago
        ]
        assert ids
        db.execute(delete(TX).where(TX.c.source_transaction_id.in_(ids)))
        record = db.get(IngestionBatch, batch)
        manifest = json.loads(json.dumps(record.manifest_payload))
        remaining = len(dataset[1]) - len(ids)
        record.row_counts = {"transactions.csv": remaining}
        # Keep manifest consistent with the row count so only history is at fault.
        manifest["tables"]["transactions.csv"]["row_count"] = remaining
        record.manifest_payload = manifest
        record.table_checksums = manifest["tables"]
    response = _get(client, batch)
    assert response.status_code == 409
    assert response.json()["detail"].startswith("Insufficient history")


@pytest.mark.parametrize(
    "damage", ["empty", "row_count", "unpublished", "generator", "cutoff", "dup"]
)
def test_fail_closed(api, damage):
    client, factory, batch = api
    with factory.begin() as db:
        record = db.get(IngestionBatch, batch)
        if damage == "empty":
            db.execute(delete(TX))
        elif damage == "row_count":
            first = db.scalar(select(TX.c.source_transaction_id).limit(1))
            db.execute(delete(TX).where(TX.c.source_transaction_id == first))
        elif damage == "unpublished":
            record.status = "STAGED"
        elif damage == "generator":
            record.manifest_payload = {
                **record.manifest_payload,
                "generator": "fixture",
            }
        elif damage == "cutoff":
            record.as_of_date = date(2026, 9, 1)
        else:
            # Two rows with the same business fingerprint but different revenue.
            first = (
                db.execute(select(TX).where(TX.c.status == "COMPLETED").limit(1))
                .mappings()
                .one()
            )
            second = db.scalar(
                select(TX.c.source_transaction_id)
                .where(TX.c.source_transaction_id != first["source_transaction_id"])
                .limit(1)
            )
            db.execute(
                update(TX)
                .where(TX.c.source_transaction_id == second)
                .values(
                    **{f: first[f] for f in FP},
                    actual_revenue=first["actual_revenue"] + 1,
                )
            )
    response = _get(client, batch)
    assert response.status_code == (404 if damage == "empty" else 409)
    assert "projections" not in response.json()


def _revenue_by_ref(rows):
    seen, by_ref = set(), defaultdict(int)
    for row in rows:
        if not row["source_customer_ref"] or row["status"] not in {
            "COMPLETED",
            "PARTIAL_REFUND",
        }:
            continue
        key = tuple(row[f] for f in FP)
        if key in seen:
            continue
        seen.add(key)
        by_ref[row["source_customer_ref"]] += int(row["actual_revenue"])
    return by_ref


def test_segments_use_only_the_pinned_batch(api, dataset):
    from api.models import SourceIdentityMapping
    from tests.security.test_golden_page import add_identity, segment

    client, factory, batch = api
    by_ref = _revenue_by_ref(dataset[1])
    pinned_ref, foreign_ref = sorted(by_ref)[:2]
    other_batch = "f" * 64
    with factory.begin() as db:
        add_identity(db, "g-pinned")
        add_identity(db, "g-foreign")
        db.add_all(
            [
                SourceIdentityMapping(
                    source_customer_id=pinned_ref,
                    golden_customer_id="g-pinned",
                    registry_version="v1",
                    source_batch_id=batch,
                    assignment_type="NEW",
                ),
                # Mapped only in another batch: must count as UNMAPPED here.
                SourceIdentityMapping(
                    source_customer_id=foreign_ref,
                    golden_customer_id="g-foreign",
                    registry_version="v1",
                    source_batch_id=other_batch,
                    assignment_type="NEW",
                ),
                segment("g-pinned", source_batch_id=batch, lifecycle="LOYAL"),
                # Newer snapshot from another batch must not relabel the segment.
                segment(
                    "g-pinned",
                    source_batch_id=other_batch,
                    lifecycle="AT_RISK",
                    rule_version="rfm-v2",
                    cutoff_at=datetime(2030, 1, 1),
                ),
                segment("g-foreign", source_batch_id=other_batch, lifecycle="NEW"),
            ]
        )
    segments = _get(client, batch).json()["segments"]
    assert [item["segment"] for item in segments["items"]] == ["LOYAL"]
    assert segments["items"][0]["observed_total"] == by_ref[pinned_ref]
    assert segments["unmapped_revenue"] == sum(by_ref.values()) - by_ref[pinned_ref]
    assert segments["no_snapshot_revenue"] == 0
    assert segments["reconciliation"]["matches_company_total"] is True


def test_forecast_run_is_persisted_and_audited(api, dataset):
    from api.models import AuditEvent, ForecastRun

    client, factory, batch = api
    app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(
        id=7, roles=[SimpleNamespace(name="analyst")]
    )
    response = client.post(
        "/forecasts/revenue/runs",
        json={
            "source_batch_id": batch,
            "horizon_months": 2,
            "scenario": {
                "planned_audience_size": 10,
                "assumed_incremental_revenue_per_customer": 1000,
            },
        },
    )
    assert response.status_code == 201, response.text
    body = response.json()
    direct = _get(client, batch, horizon_months=2).json()
    # The stored result is the same forecast as the read endpoint, plus a scenario
    # that is labelled as an assumption and never folded into the headline.
    assert body["forecast_id"] == direct["forecast_id"]
    assert body["result"]["projections"] == direct["projections"]
    scenario = body["result"]["scenario"]
    assert scenario["label"] == "ASSUMPTION_ONLY"
    assert scenario["excluded_from_headline"] is True
    with factory() as db:
        run = db.scalars(select(ForecastRun)).one()
        assert (run.id, run.created_by, run.source_batch_id) == (
            body["run_id"],
            7,
            batch,
        )
        event = db.scalars(
            select(AuditEvent).where(AuditEvent.event_type == "FORECAST_GENERATED")
        ).one()
        assert event.actor_id == 7 and event.entity_id == str(run.id)
        assert event.details["scenario_included"] is True
    listing = client.get("/forecasts/revenue/runs").json()
    assert listing["empty"] is False
    assert listing["runs"][0]["run_id"] == body["run_id"]
    assert listing["runs"][0]["has_scenario"] is True
