"""Iterasi 4: otorisasi CR-DEMO-01, loader product suitability, dan seed run sintetis.

Semua pengujian memakai data SINTETIS dan DB SQLite sementara.
"""

from __future__ import annotations

import importlib.util
import json
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, insert, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from api.database import SQLITE_SCHEMA_TRANSLATE_MAP, Base
from api.decision_inputs import (
    CR_DEMO_01,
    load_product_suitability,
    load_serving_score_row,
)
from api.models import (
    Customer,
    GoldenCustomer,
    ModelPredictionRecord,
    ModelPredictionRun,
    Role,
    SourceIdentityMapping,
    User,
)
from api.synthetic_feed import SIMULATED_LABEL
from services.data.ingestion.source_tables import SOURCE_TABLES
from services.decision.nba.engine import EligibilityProfile
from services.decision.nba.serving import (
    SCORE_STATE_READY,
    evaluate_customer,
    lookup_scores,
)

CUTOFF = datetime(2026, 12, 1, tzinfo=timezone.utc)
BATCH = "batch-iter4"
REGISTRY = "test-registry-iter4"
ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def db():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    ).execution_options(schema_translate_map=SQLITE_SCHEMA_TRANSLATE_MAP)
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine, expire_on_commit=False)()
    try:
        yield session
    finally:
        session.close()
        engine.dispose()


@pytest.fixture
def demo_gate_open(monkeypatch):
    monkeypatch.setenv("VTEKI_ALLOW_SYNTHETIC_DEMO", "true")
    monkeypatch.delenv("APP_ENV", raising=False)
    monkeypatch.delenv("VERCEL_ENV", raising=False)


@pytest.fixture
def demo_gate_closed(monkeypatch):
    monkeypatch.delenv("VTEKI_ALLOW_SYNTHETIC_DEMO", raising=False)
    monkeypatch.delenv("VTEKI_DEMO_SYNTHETIC_FEED", raising=False)
    monkeypatch.delenv("APP_ENV", raising=False)
    monkeypatch.delenv("VERCEL_ENV", raising=False)


def _roles_and_users(db):
    analyst_role, admin_role = Role(name="analyst"), Role(name="admin")
    db.add_all([analyst_role, admin_role])
    db.flush()
    analyst = User(email="analyst@example.com", password_hash="x", roles=[analyst_role])
    admin = User(email="admin@example.com", password_hash="x", roles=[admin_role])
    db.add_all([analyst, admin])
    db.flush()
    return analyst, admin


def _run_with_row(
    db,
    golden_id: str,
    *,
    contract_status: str = "SCHEMA_PARTIAL",
    synthetic: bool = True,
    usage_approved: bool | None = True,
    submitted_by: int = 1,
    reviewed_by: int = 2,
    model_author: int | None = 1,
    score: float = 0.72,
    band: str = "HIGH",
) -> ModelPredictionRun:
    manifest = {"development_only": True, "rows": 1}
    if synthetic:
        manifest["is_simulated"] = True
    run = ModelPredictionRun(
        model_version="m-iter4",
        feature_set_version="f-iter4",
        label_version="l-iter4",
        prediction_type="CHURN",
        producer_version="p-iter4",
        manifest_hash=uuid4().hex,
        record_count=1,
        review_status="reviewed",
        manifest=manifest,
        submitted_by=submitted_by,
        reviewed_by=reviewed_by,
        reviewed_at=CUTOFF,
        usage_approved=usage_approved,
        usage_decided_by=2,
        usage_decided_at=CUTOFF,
        model_author=model_author,
    )
    db.add(run)
    db.flush()
    source = {
        "propensity_purchase": 0.6,
        "propensity_renew": 0.5,
        "clv_amount": 3_000_000.0,
        "clv_tier": "GOLD",
        "lifecycle_stage": "AT_RISK",
    }
    if synthetic:
        source["is_simulated"] = True
    db.add(
        ModelPredictionRecord(
            run_id=run.id,
            customer_id=golden_id,
            cutoff_at=(CUTOFF - timedelta(days=1)).isoformat(),
            prediction_date="2026-11-30",
            score=score,
            band=band,
            contract_status=contract_status,
            reason_codes=["PURCHASE_RECENCY_90D"],
            record_fingerprint=uuid4().hex,
            source_record=source,
        )
    )
    db.flush()
    return run


def _fill_required(table, values: dict) -> dict:
    """Isi kolom NOT NULL yang tidak disebut agar INSERT sintetis valid di SQLite."""
    row = dict(values)
    for column in table.columns:
        if column.name in row or column.nullable or column.server_default is not None:
            continue
        kind = type(column.type).__name__
        if kind in ("String", "Text"):
            row[column.name] = "x"
        elif kind == "Boolean":
            row[column.name] = True
        elif kind in ("Integer", "BigInteger", "SmallInteger"):
            row[column.name] = 0
        elif kind in ("DateTime",):
            row[column.name] = CUTOFF
        elif kind == "Date":
            row[column.name] = date(2026, 1, 1)
        elif kind == "JSON":
            row[column.name] = []
        else:
            row[column.name] = "x"
    return row


def _insert(db, table_name: str, values: dict) -> None:
    table = SOURCE_TABLES[table_name]
    base = {"source_batch_id": BATCH, **values}
    if "created_at" in table.c.keys():
        base["created_at"] = CUTOFF
    db.execute(insert(table), [_fill_required(table, base)])


def _map(db, golden_id: str, source_id: str) -> None:
    db.execute(
        insert(SourceIdentityMapping),
        [
            {
                "source_customer_id": source_id,
                "golden_customer_id": golden_id,
                "registry_version": REGISTRY,
                "source_batch_id": BATCH,
                "assignment_type": "EXACT",
                "assigned_at": CUTOFF,
            }
        ],
    )


def _catalogue(db, code, item_type, category, *, available=True, status="ACTIVE"):
    _insert(
        db,
        "catalogue_items",
        {
            "item_code": code,
            "item_type": item_type,
            "name": f"Item {code}",
            "category": category,
            "subcategory": "SUB",
            "list_price": 100000,
            "duration_minutes": 30 if item_type == "SERVICE" else None,
            "availability_flag": available,
            "suitability_flags": [],
            "approved_facts": {},
            "status": status,
        },
    )


# ---------------------------------------------------------------------------
# CR-DEMO-01: gerbang serving skor sintetis
# ---------------------------------------------------------------------------


def test_cr_demo_gate_open_serves_approved_synthetic_run(db, demo_gate_open):
    analyst, admin = _roles_and_users(db)
    golden = str(uuid4())
    _run_with_row(
        db,
        golden,
        submitted_by=analyst.id,
        reviewed_by=admin.id,
        model_author=analyst.id,
    )

    row = load_serving_score_row(db, golden)

    assert row["contract_status"] == "CONTRACT_COMPLIANT"
    assert row["contract_exemption"] == CR_DEMO_01
    assert row["is_simulated"] is True
    lookup = lookup_scores(row, customer_id=golden)
    assert lookup.usable is True
    assert lookup.state == SCORE_STATE_READY


def test_cr_demo_gate_closed_keeps_schema_partial_rejected(db, demo_gate_closed):
    analyst, admin = _roles_and_users(db)
    golden = str(uuid4())
    _run_with_row(
        db,
        golden,
        submitted_by=analyst.id,
        reviewed_by=admin.id,
        model_author=analyst.id,
    )

    row = load_serving_score_row(db, golden)

    assert row["contract_status"] == "SCHEMA_PARTIAL"
    assert row["contract_exemption"] is None
    assert lookup_scores(row, customer_id=golden).usable is False


def test_cr_demo_requires_synthetic_label_on_run_and_row(db, demo_gate_open):
    analyst, admin = _roles_and_users(db)
    golden = str(uuid4())
    _run_with_row(
        db,
        golden,
        synthetic=False,
        submitted_by=analyst.id,
        reviewed_by=admin.id,
        model_author=analyst.id,
    )

    row = load_serving_score_row(db, golden)

    assert row["contract_status"] == "SCHEMA_PARTIAL"
    assert row["contract_exemption"] is None


def test_cr_demo_requires_usage_approval(db, demo_gate_open):
    analyst, admin = _roles_and_users(db)
    golden = str(uuid4())
    _run_with_row(
        db,
        golden,
        usage_approved=None,
        submitted_by=analyst.id,
        reviewed_by=admin.id,
        model_author=analyst.id,
    )

    row = load_serving_score_row(db, golden)

    assert row["contract_status"] == "SCHEMA_PARTIAL"
    assert lookup_scores(row, customer_id=golden).usable is False


def test_cr_demo_never_exempts_invalid_score(db, demo_gate_open):
    analyst, admin = _roles_and_users(db)
    golden = str(uuid4())
    _run_with_row(
        db,
        golden,
        contract_status="INVALID_SCORE",
        submitted_by=analyst.id,
        reviewed_by=admin.id,
        model_author=analyst.id,
    )

    row = load_serving_score_row(db, golden)

    assert row["contract_status"] == "INVALID_SCORE"
    assert row["contract_exemption"] is None


def test_cr_demo_is_never_active_in_production(db, monkeypatch):
    monkeypatch.setenv("VTEKI_ALLOW_SYNTHETIC_DEMO", "true")
    monkeypatch.setenv("APP_ENV", "production")
    analyst, admin = _roles_and_users(db)
    golden = str(uuid4())
    _run_with_row(
        db,
        golden,
        submitted_by=analyst.id,
        reviewed_by=admin.id,
        model_author=analyst.id,
    )

    row = load_serving_score_row(db, golden)

    assert row["contract_status"] == "SCHEMA_PARTIAL"
    assert row["contract_exemption"] is None


def test_cr_demo_still_enforces_separation_of_duties(db, demo_gate_open):
    analyst, admin = _roles_and_users(db)
    golden = str(uuid4())
    # Pengaju juga peninjau: tetap ditolak walau gerbang demo terbuka.
    _run_with_row(
        db,
        golden,
        submitted_by=analyst.id,
        reviewed_by=analyst.id,
        model_author=analyst.id,
    )

    row = load_serving_score_row(db, golden)
    lookup = lookup_scores(row, customer_id=golden)

    assert lookup.usable is False
    assert lookup.unavailable_reason == "MODEL_RUN_REVIEWED_BY_SUBMITTER"


def test_full_evaluation_of_approved_demo_score_is_simulated_and_dynamic(
    db, demo_gate_open
):
    analyst, admin = _roles_and_users(db)
    golden = str(uuid4())
    _run_with_row(
        db,
        golden,
        submitted_by=analyst.id,
        reviewed_by=admin.id,
        model_author=analyst.id,
    )
    _map(db, golden, "UAT-IT4")

    now = datetime(2026, 12, 2, 10, 0, tzinfo=timezone.utc)
    output = evaluate_customer(
        customer_ref=golden,
        correlation_id="it4-eval",
        score_row=load_serving_score_row(db, golden),
        consent_doc={
            "customer_id": golden,
            "global_consent": {"status": "OPT_IN", "is_global_opt_out": False},
            "channels": {
                "email": {
                    "status": "OPT_IN",
                    "opt_in": True,
                    "effective_permission": "ALLOWED",
                }
            },
            "unknown_expired_policy": "BLOCKED",
            "identity_merge_policy": "MOST_RESTRICTIVE_WINS",
            "most_restrictive_wins": True,
            "is_simulated": True,
            "simulated_label": SIMULATED_LABEL,
        },
        complaint_tickets=[],
        contact_history=[],
        eligibility=EligibilityProfile(golden, 400, 20, True, ["PERSONAL_CARE"], False),
        product_suitability=load_product_suitability(db, golden_ref=golden),
        evaluation_date=now,
    )
    body = output.to_api_response(decision_id=1, status="proposed")

    assert body["score_state"] == SCORE_STATE_READY
    assert body["serving_ready"] is True
    assert body["is_simulated"] is True
    assert body["selected_action"] != "NO_ACTION"
    assert isinstance(body["expected_value"], float)


# ---------------------------------------------------------------------------
# Product suitability loader
# ---------------------------------------------------------------------------


def test_suitability_none_without_identity_mapping(db, demo_gate_open):
    assert load_product_suitability(db, golden_ref=str(uuid4())) is None


def test_suitability_none_when_catalogue_empty_and_gate_closed(db, demo_gate_closed):
    golden = str(uuid4())
    _map(db, golden, "UAT-X")
    assert load_product_suitability(db, golden_ref=golden) is None


def test_suitability_demo_sample_flagged_simulated_when_catalogue_empty(
    db, demo_gate_open
):
    golden = str(uuid4())
    _map(db, golden, "UAT-Y")

    suitability = load_product_suitability(db, golden_ref=golden)

    assert suitability is not None
    assert suitability.is_simulated is True
    assert suitability.unsuitable_action_ids == []
    assert "RETENTION_OUTREACH" in suitability.available_action_ids
    assert "NO_ACTION" not in suitability.available_action_ids


def test_suitability_derived_from_catalogue_and_history(db, demo_gate_closed):
    golden = str(uuid4())
    _map(db, golden, "CUST-HIST")
    # Riwayat: pelanggan pernah membeli item PERSONAL_CARE.
    _catalogue(db, "ITM-PC-1", "PRODUCT", "PERSONAL_CARE")
    _insert(
        db,
        "transactions",
        {
            "source_transaction_id": "TX-1",
            "source_customer_ref": "CUST-HIST",
            "source_system": "POS",
            "channel_code": "STORE",
            "transaction_datetime": CUTOFF,
            "gross_amount": 100000,
            "net_amount": 100000,
            "actual_revenue": 100000,
            "status": "COMPLETED",
        },
    )
    _insert(
        db,
        "transaction_items",
        {
            "source_item_id": "TI-1",
            "source_transaction_id": "TX-1",
            "item_type": "PRODUCT",
            "item_code": "ITM-PC-1",
            "qty": 1,
            "unit_price": 100000,
            "line_amount": 100000,
        },
    )
    # Katalog tersedia: produk kategori historis, layanan (UPSELL), dan kategori bersebelahan.
    _catalogue(db, "ITM-PC-2", "PRODUCT", "PERSONAL_CARE")
    _catalogue(db, "SVC-1", "SERVICE", "PERSONAL_CARE")
    _catalogue(db, "ITM-HC-1", "PRODUCT", "HAIR_CARE")

    suitability = load_product_suitability(db, golden_ref=golden)

    assert suitability.is_simulated is False
    for action in ("RETENTION_OUTREACH", "SERVICE_REMINDER", "CROSS_SELL", "UPSELL"):
        assert action in suitability.available_action_ids, action
    assert suitability.unsuitable_action_ids == []


def test_suitability_fails_closed_without_history_or_matching_items(db, demo_gate_open):
    golden = str(uuid4())
    _map(db, golden, "CUST-NOHIST")
    # Katalog berisi data, tetapi pelanggan tidak punya riwayat dan tidak ada layanan.
    _catalogue(db, "ITM-PC-9", "PRODUCT", "PERSONAL_CARE")

    suitability = load_product_suitability(db, golden_ref=golden)

    assert suitability.is_simulated is False
    assert set(suitability.unsuitable_action_ids) == {
        "RETENTION_OUTREACH",
        "SERVICE_REMINDER",
        "CROSS_SELL",
        "UPSELL",
    }
    # Aksi tanpa rujukan katalog tetap tersedia; daftar available tidak pernah kosong.
    assert "RENEWAL_REMINDER" in suitability.available_action_ids
    assert suitability.available_action_ids


def test_suitability_unavailable_item_does_not_satisfy_action(db, demo_gate_closed):
    golden = str(uuid4())
    _map(db, golden, "CUST-UNAV")
    # Pelanggan pernah membeli item NAIL_CARE, tetapi seluruh item NAIL_CARE kini tidak tersedia.
    _catalogue(db, "ITM-NC-1", "PRODUCT", "NAIL_CARE", available=False)
    _insert(
        db,
        "transactions",
        {
            "source_transaction_id": "TX-2",
            "source_customer_ref": "CUST-UNAV",
            "source_system": "POS",
            "channel_code": "STORE",
            "transaction_datetime": CUTOFF,
            "gross_amount": 1,
            "net_amount": 1,
            "actual_revenue": 1,
            "status": "COMPLETED",
        },
    )
    _insert(
        db,
        "transaction_items",
        {
            "source_item_id": "TI-2",
            "source_transaction_id": "TX-2",
            "item_type": "PRODUCT",
            "item_code": "ITM-NC-1",
            "qty": 1,
            "unit_price": 1,
            "line_amount": 1,
        },
    )

    suitability = load_product_suitability(db, golden_ref=golden)

    assert "RETENTION_OUTREACH" in suitability.unsuitable_action_ids
    assert "SERVICE_REMINDER" in suitability.unsuitable_action_ids
    assert "CROSS_SELL" in suitability.unsuitable_action_ids


# ---------------------------------------------------------------------------
# Seed demo (scripts/seed_demo_approved_model.py)
# ---------------------------------------------------------------------------


def _load_seed_module():
    spec = importlib.util.spec_from_file_location(
        "seed_demo_approved_model", ROOT / "scripts" / "seed_demo_approved_model.py"
    )
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def _roles_only(db) -> None:
    db.add_all([Role(name="analyst"), Role(name="admin")])
    db.flush()


def _approved_customer(db, golden_id: str, code: str):
    db.add(
        GoldenCustomer(
            golden_customer_id=golden_id,
            first_source_batch_id=BATCH,
            anchor_source_id=code,
            status="APPROVED",
        )
    )
    db.add(
        Customer(
            customer_code=code,
            full_name=f"Pelanggan {code}",
            email=f"{code.lower()}@example.com",
            segment="uat",
            is_demo=False,
            golden_customer_id=golden_id,
        )
    )
    db.flush()
    _map(db, golden_id, code)


SEED_ENV = {
    "DEMO100_ANALYST_PASSWORD": "analyst-demo-password-123",
    "DEMO100_ADMIN_PASSWORD": "admin-demo-password-123",
}


def test_seed_refuses_without_demo_gate(db, demo_gate_closed):
    seed = _load_seed_module()
    _approved_customer(db, str(uuid4()), "SEED-1")
    with pytest.raises(seed.SeedRefused, match="gerbang demo"):
        seed.seed(db, limit=2, env=dict(SEED_ENV))


def test_seed_refuses_when_no_approved_identity_exists(db, demo_gate_open):
    seed = _load_seed_module()
    _roles_only(db)
    env = {**SEED_ENV, "VTEKI_ALLOW_SYNTHETIC_DEMO": "true"}
    with pytest.raises(seed.SeedRefused, match="Golden Customer APPROVED"):
        seed.seed(db, limit=2, env=env)


def test_seed_imports_reviews_and_approves_under_sod(db, demo_gate_open):
    seed = _load_seed_module()
    _roles_only(db)
    _approved_customer(db, str(uuid4()), "SEED-2")
    _approved_customer(db, str(uuid4()), "SEED-3")
    env = {**SEED_ENV, "VTEKI_ALLOW_SYNTHETIC_DEMO": "true"}

    summary = seed.seed(db, limit=3, env=env, now=CUTOFF + timedelta(days=5))

    run = db.get(ModelPredictionRun, summary["run_id"])
    analyst = db.scalar(select(User).where(User.email == "analyst.demo100@example.com"))
    admin = db.scalar(select(User).where(User.email == "admin.demo100@example.com"))
    assert summary["import_state"] == "CREATED"
    assert summary["usage_state"] == "APPROVED_NOW"
    assert run.submitted_by == analyst.id
    assert run.reviewed_by == admin.id
    assert run.reviewed_by != run.submitted_by
    assert run.usage_approved is True
    assert run.model_author == analyst.id
    assert run.usage_decided_by == admin.id
    assert run.review_status == "reviewed"
    records = db.scalars(
        select(ModelPredictionRecord).where(ModelPredictionRecord.run_id == run.id)
    ).all()
    assert len(records) == 2
    assert {r.contract_status for r in records} == {"SCHEMA_PARTIAL"}
    assert all(r.source_record["is_simulated"] is True for r in records)
    assert len({r.customer_id for r in records}) == 2
    assert run.manifest["is_simulated"] is True
    assert json.dumps(run.manifest)  # serializable, tidak ada objek tersembunyi


def test_seed_is_idempotent_and_serves_each_customer(db, demo_gate_open):
    seed = _load_seed_module()
    _roles_only(db)
    golden = str(uuid4())
    _approved_customer(db, golden, "SEED-4")
    env = {**SEED_ENV, "VTEKI_ALLOW_SYNTHETIC_DEMO": "true"}

    first = seed.seed(db, limit=1, env=env, now=CUTOFF + timedelta(days=5))
    second = seed.seed(db, limit=1, env=env, now=CUTOFF + timedelta(days=5))

    assert first["run_id"] == second["run_id"]
    assert second["import_state"] == "EXISTING_RUN"
    assert second["usage_state"] == "ALREADY_APPROVED"
    assert len(db.scalars(select(ModelPredictionRun)).all()) == 1
    row = load_serving_score_row(db, golden)
    assert row["contract_exemption"] == CR_DEMO_01
    assert lookup_scores(row, customer_id=golden).usable is True


def test_seed_profiles_span_several_churn_bands():
    seed = _load_seed_module()
    bands = {seed.band_for(profile["score"]) for profile in seed.PROFILES}
    assert len(bands) >= 3
    assert seed.band_for(0.85) == "VERY_HIGH"
    assert seed.band_for(0.1) == "LOW"
