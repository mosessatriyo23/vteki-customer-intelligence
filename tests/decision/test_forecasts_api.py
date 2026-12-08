"""Tests for GET /forecasts wired to services.decision.forecasting.projector."""

from __future__ import annotations

from datetime import datetime, timezone

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, insert
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from api.database import SQLITE_SCHEMA_TRANSLATE_MAP, Base, get_db
from api.main import app
from api.models import (
    BatchJob,
    Campaign,
    CampaignContactHistory,
    CampaignMeasurement,
    Customer,
    Role,
    User,
)
from api.security import create_access_token, hash_password
from services.data.ingestion.source_tables import SOURCE_TABLES


def _make_client():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
        execution_options={"schema_translate_map": SQLITE_SCHEMA_TRANSLATE_MAP},
    )
    Base.metadata.create_all(bind=engine)
    factory = sessionmaker(autocommit=False, autoflush=False, bind=engine)

    with factory() as db:
        role = Role(name="analyst")
        db.add(role)
        db.flush()
        user = User(
            email="forecast.analyst@example.com",
            password_hash=hash_password("Forecast-Analyst-Pass-123!"),
            roles=[role],
        )
        db.add(user)
        db.commit()
        token = create_access_token(user)

    def override_get_db():
        db = factory()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    client = TestClient(app)
    headers = {"Authorization": f"Bearer {token}"}
    return client, factory, headers


def test_forecasts_requires_auth_and_awaits_outcomes_when_empty():
    client, _, headers = _make_client()
    try:
        assert client.get("/forecasts").status_code == 401
        res = client.get("/forecasts", headers=headers)
        assert res.status_code == 200
        body = res.json()
        assert body["status"] == "AWAITING_OUTCOMES"
        assert body["label"] == "ASSUMPTION_ONLY"
        assert body["scenarios"] is None
        assert body["horizons_months"] == [1, 2, 3]
        assert body["model_status"]["has_usage_approved_model"] is False
    finally:
        app.dependency_overrides.clear()


def test_forecasts_fails_closed_without_transaction_baseline():
    client, factory, headers = _make_client()
    try:
        with factory() as db:
            customer = Customer(
                customer_code="CUST-FC-1",
                full_name="Forecast Test Customer",
                email="fc1@example.com",
                segment="AT_RISK",
                is_demo=False,
            )
            db.add(customer)
            db.flush()
            campaign = Campaign(
                name="Retention Sim",
                target_segment="AT_RISK",
                channel="email_sim",
                ab_test_ratio=90,
                status="Active",
            )
            db.add(campaign)
            db.flush()
            job = BatchJob(
                kind="campaign_execution",
                payload={"campaign_id": campaign.id},
                status="completed",
            )
            db.add(job)
            db.flush()
            db.add(
                CampaignContactHistory(
                    execution_job_id=job.id,
                    campaign_id=campaign.id,
                    customer_id=customer.id,
                    customer_ref="golden-fc-1",
                    action_id="RETENTION_OUTREACH",
                    channel="email_sim",
                    sent_at=datetime(2026, 11, 15, tzinfo=timezone.utc),
                    is_commercial=True,
                )
            )
            db.add(
                CampaignMeasurement(
                    campaign_id=campaign.id,
                    metric_name="incremental_revenue",
                    observed_value=500_000.0,
                    incremental_value=200_000.0,
                    source_mode="simulated",
                    measurement_status="COMPUTED",
                )
            )
            db.commit()

        res = client.get("/forecasts", headers=headers)
        assert res.status_code == 200
        body = res.json()
        assert body["status"] == "INSUFFICIENT_BASELINE_DATA"
        assert body["scenarios"] is None
        assert body["data_source"]["baseline_months_count"] == 0
    finally:
        app.dependency_overrides.clear()


def test_forecasts_computes_scenarios_from_real_measurements_and_transactions():
    client, factory, headers = _make_client()
    try:
        with factory() as db:
            customer = Customer(
                customer_code="CUST-FC-2",
                full_name="Forecast Ready Customer",
                email="fc2@example.com",
                segment="AT_RISK",
                is_demo=False,
            )
            db.add(customer)
            db.flush()
            campaign = Campaign(
                name="Retention Sim 2",
                target_segment="AT_RISK",
                channel="email_sim",
                ab_test_ratio=90,
                status="Active",
            )
            db.add(campaign)
            db.flush()
            job = BatchJob(
                kind="campaign_execution",
                payload={"campaign_id": campaign.id},
                status="completed",
            )
            db.add(job)
            db.flush()
            db.add(
                CampaignContactHistory(
                    execution_job_id=job.id,
                    campaign_id=campaign.id,
                    customer_id=customer.id,
                    customer_ref="golden-fc-2",
                    action_id="RETENTION_OUTREACH",
                    channel="email_sim",
                    sent_at=datetime(2026, 11, 15, tzinfo=timezone.utc),
                    is_commercial=True,
                )
            )
            db.add(
                CampaignMeasurement(
                    campaign_id=campaign.id,
                    metric_name="incremental_revenue",
                    observed_value=600_000.0,
                    incremental_value=300_000.0,
                    source_mode="simulated",
                    measurement_status="COMPUTED",
                )
            )
            txns = SOURCE_TABLES["transactions"]
            db.execute(
                insert(txns),
                [
                    {
                        "source_transaction_id": "TXN-FC-1",
                        "source_customer_ref": None,
                        "source_system": "POS",
                        "branch_code": None,
                        "channel_code": "IN_STORE",
                        "transaction_datetime": datetime(
                            2026, 9, 10, 10, 0, tzinfo=timezone.utc
                        ),
                        "gross_amount": 1_000_000,
                        "discount_amount": 0,
                        "net_amount": 1_000_000,
                        "refund_amount": 0,
                        "actual_revenue": 1_000_000,
                        "status": "COMPLETED",
                        "source_batch_id": "batch-fc",
                        "created_at": datetime(2026, 9, 10, 10, 0, tzinfo=timezone.utc),
                    },
                    {
                        "source_transaction_id": "TXN-FC-2",
                        "source_customer_ref": None,
                        "source_system": "POS",
                        "branch_code": None,
                        "channel_code": "IN_STORE",
                        "transaction_datetime": datetime(
                            2026, 10, 12, 10, 0, tzinfo=timezone.utc
                        ),
                        "gross_amount": 1_200_000,
                        "discount_amount": 0,
                        "net_amount": 1_200_000,
                        "refund_amount": 0,
                        "actual_revenue": 1_200_000,
                        "status": "COMPLETED",
                        "source_batch_id": "batch-fc",
                        "created_at": datetime(
                            2026, 10, 12, 10, 0, tzinfo=timezone.utc
                        ),
                    },
                ],
            )
            db.commit()

        res = client.get("/forecasts?horizon_months=2", headers=headers)
        assert res.status_code == 200
        body = res.json()
        assert body["status"] == "COMPUTED_SCENARIOS"
        assert body["label"] == "ASSUMPTION_ONLY"
        assert body["horizons_months"] == [1, 2]
        assert body["is_simulated"] is True
        assert body["data_source"]["baseline_months_count"] == 2
        assert body["data_source"]["treated_customers"] == 1
        assert set(body["scenarios"]) == {"conservative", "base", "optimistic"}
        assert body["scenarios"]["base"]["baseline_total"] == 2_200_000.0
        assert (
            body["scenarios"]["conservative"]["incremental_total"]
            < body["scenarios"]["base"]["incremental_total"]
            < body["scenarios"]["optimistic"]["incremental_total"]
        )
        assert any("SIMULASI" in item for item in body["assumptions"])
    finally:
        app.dependency_overrides.clear()
