"""End-to-end API smoke test for the VTEKI demo flow (synthetic demo gate only).

Verifies the complete chain without mocking domain services:
  Customer 360 -> Identity Match/Review -> Model Review (SoD) -> Usage Approval
  -> NBA Evaluation -> Campaign Approval & Simulator -> Measurement & Monitoring
  -> Revenue Forecasting -> Audit Reconstruction.
"""

from __future__ import annotations

import hashlib
import json
from datetime import date, datetime, timedelta, timezone

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, insert
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from api.database import SQLITE_SCHEMA_TRANSLATE_MAP, Base, get_db
from api.demo_accounts import provision_demo_accounts
from api.main import app
from api.models import (
    GoldenCustomer,
    ProfileSnapshot,
    RFMLifecycleSnapshot,
    Role,
    SourceIdentityMapping,
)
from api.synthetic_feed import SIMULATED_LABEL
from services.data.ingestion.source_tables import SOURCE_TABLES
from worker import tasks as worker_tasks


def _login(client: TestClient, email: str, password: str) -> dict[str, str]:
    res = client.post("/auth/login", json={"email": email, "password": password})
    assert res.status_code == 200, res.text
    token = res.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def test_end_to_end_demo_flow_smoke(monkeypatch):
    monkeypatch.setenv("VTEKI_ALLOW_SYNTHETIC_DEMO", "true")
    monkeypatch.delenv("VERCEL_ENV", raising=False)
    monkeypatch.delenv("APP_ENV", raising=False)

    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
        execution_options={"schema_translate_map": SQLITE_SCHEMA_TRANSLATE_MAP},
    )
    Base.metadata.create_all(bind=engine)
    factory = sessionmaker(autocommit=False, autoflush=False, bind=engine)

    demo_passwords = {
        "DEMO_ADMIN_PASSWORD": "Admin-Demo-Password-2026!",
        "DEMO_ANALYST_PASSWORD": "Analyst-Demo-Password-2026!",
        "DEMO_OPERATOR_PASSWORD": "Operator-Demo-Password-2026!",
        "DEMO_CAMPAIGN_MANAGER_PASSWORD": "Campaign-Demo-Password-2026!",
    }

    now = datetime.now(timezone.utc).replace(microsecond=0)
    cutoff = now - timedelta(days=1)
    golden_id = "11111111-2222-3333-4444-555555555555"
    source_code = "CRM-SINTETIS-E2E-001"
    batch_id = "batch-sintetis-e2e"

    with factory() as db:
        for role_name in ("admin", "analyst", "operator", "campaign_manager"):
            db.add(Role(name=role_name))
        db.flush()
        outcomes = provision_demo_accounts(db, env=demo_passwords)
        assert all(item["status"] == "created" for item in outcomes)

        # Seed Golden Customer + source tables (all clearly synthetic)
        db.add(
            GoldenCustomer(
                golden_customer_id=golden_id,
                first_source_batch_id=batch_id,
                anchor_source_id=source_code,
                status="APPROVED",
                created_at=cutoff,
                updated_at=cutoff,
            )
        )
        db.add(
            SourceIdentityMapping(
                source_customer_id=source_code,
                golden_customer_id=golden_id,
                source_batch_id=batch_id,
                registry_version="v1",
                assignment_type="EXACT",
                assigned_at=cutoff,
            )
        )
        db.add(
            ProfileSnapshot(
                golden_customer_id=golden_id,
                cutoff_at=cutoff,
                generated_at=cutoff,
                identity_registry_version="v1",
                rule_version="v1",
                source_batch_id=batch_id,
                identity_status="APPROVED",
                source_identity_count=1,
                first_join_date=date(2025, 1, 10),
                transaction_count=4,
                retained_revenue=2_400_000,
                visit_count=3,
                renewal_count=1,
            )
        )
        db.add(
            RFMLifecycleSnapshot(
                golden_customer_id=golden_id,
                cutoff_at=cutoff,
                generated_at=cutoff,
                identity_registry_version="v1",
                rule_version="v1",
                source_batch_id=batch_id,
                identity_status="APPROVED",
                recency_days=25,
                frequency=4,
                monetary=2_400_000,
                r_score=3,
                f_score=4,
                m_score=5,
                rfm_code="345",
                tenure_days=300,
                transactions_60d=2,
                transactions_90d=3,
                revenue_90d=1_800_000,
                lifecycle="AT_RISK",
            )
        )
        db.execute(
            insert(SOURCE_TABLES["branches"]),
            [
                {
                    "branch_code": "JKT-01",
                    "branch_name": "Klinik Jakarta Selatan",
                    "city": "Jakarta",
                    "region": "Jabodetabek",
                    "active_flag": True,
                    "source_batch_id": batch_id,
                    "created_at": cutoff,
                }
            ],
        )
        db.execute(
            insert(SOURCE_TABLES["crm_customers"]),
            [
                {
                    "crm_customer_id": source_code,
                    "full_name": "SINTETIS Nadia Pratama",
                    "phone_raw": "081200000000",
                    "email_raw": "nadia.sintetis@example.com",
                    "birth_month": 5,
                    "gender": "F",
                    "city": "Jakarta",
                    "member_code": "MBR-E2E-1",
                    "membership_tier": "GOLD",
                    "join_date": date(2025, 1, 10),
                    "preferred_branch_code": "JKT-01",
                    "status": "ACTIVE",
                    "source_updated_at": cutoff,
                    "source_batch_id": batch_id,
                    "created_at": cutoff,
                }
            ],
        )
        db.execute(
            insert(SOURCE_TABLES["catalogue_items"]),
            [
                {
                    "item_code": "ITEM-HC-01",
                    "item_type": "PRODUCT",
                    "name": "Hair Care Serum",
                    "category": "HAIR_CARE",
                    "subcategory": "SERUM",
                    "list_price": 350_000,
                    "duration_minutes": None,
                    "availability_flag": True,
                    "suitability_flags": [],
                    "approved_facts": [],
                    "status": "ACTIVE",
                    "source_batch_id": batch_id,
                    "created_at": cutoff,
                }
            ],
        )
        db.execute(
            insert(SOURCE_TABLES["transactions"]),
            [
                {
                    "source_transaction_id": "TXN-E2E-1",
                    "source_customer_ref": source_code,
                    "source_system": "POS",
                    "branch_code": "JKT-01",
                    "channel_code": "IN_STORE",
                    "transaction_datetime": now - timedelta(days=45),
                    "gross_amount": 1_200_000,
                    "discount_amount": 0,
                    "net_amount": 1_200_000,
                    "refund_amount": 0,
                    "actual_revenue": 1_200_000,
                    "status": "COMPLETED",
                    "source_batch_id": batch_id,
                    "created_at": cutoff,
                },
                {
                    "source_transaction_id": "TXN-E2E-2",
                    "source_customer_ref": source_code,
                    "source_system": "POS",
                    "branch_code": "JKT-01",
                    "channel_code": "IN_STORE",
                    "transaction_datetime": now - timedelta(days=15),
                    "gross_amount": 1_200_000,
                    "discount_amount": 0,
                    "net_amount": 1_200_000,
                    "refund_amount": 0,
                    "actual_revenue": 1_200_000,
                    "status": "COMPLETED",
                    "source_batch_id": batch_id,
                    "created_at": cutoff,
                },
            ],
        )
        db.execute(
            insert(SOURCE_TABLES["transaction_items"]),
            [
                {
                    "source_item_id": "TXNI-E2E-1",
                    "source_transaction_id": "TXN-E2E-1",
                    "item_type": "PRODUCT",
                    "item_code": "ITEM-HC-01",
                    "qty": 1,
                    "unit_price": 350_000,
                    "line_amount": 350_000,
                    "source_batch_id": batch_id,
                    "created_at": cutoff,
                }
            ],
        )
        db.execute(
            insert(SOURCE_TABLES["consent_events"]),
            [
                {
                    "source_consent_id": "CNS-E2E-1",
                    "source_customer_ref": source_code,
                    "purpose": "MARKETING",
                    "channel_code": "EMAIL",
                    "state": "OPT_IN",
                    "captured_at": now - timedelta(days=60),
                    "expires_at": now + timedelta(days=180),
                    "capture_source": "SYNTHETIC_DEMO_APP",
                    "source_batch_id": batch_id,
                    "created_at": cutoff,
                }
            ],
        )
        db.commit()

    def override_get_db():
        db = factory()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    app.state.audit_session_factory = factory
    monkeypatch.setattr(worker_tasks, "SessionLocal", factory)
    client = TestClient(app)

    try:
        # 1. Login 4 distinct roles
        admin_h = _login(
            client, "admin.demo100@example.com", demo_passwords["DEMO_ADMIN_PASSWORD"]
        )
        analyst_h = _login(
            client,
            "analyst.demo100@example.com",
            demo_passwords["DEMO_ANALYST_PASSWORD"],
        )
        operator_h = _login(
            client,
            "operator.demo100@example.com",
            demo_passwords["DEMO_OPERATOR_PASSWORD"],
        )
        cm_h = _login(
            client,
            "campaign.demo100@example.com",
            demo_passwords["DEMO_CAMPAIGN_MANAGER_PASSWORD"],
        )
        analyst_id = client.get("/auth/me", headers=analyst_h).json()["id"]

        # 2. Customer 360 & Golden Identity Link
        reg = client.post(
            "/customers",
            json={
                "customer_code": source_code,
                "full_name": "SINTETIS Nadia Pratama",
                "email": "nadia.sintetis@example.com",
                "segment": "AT_RISK",
            },
            headers=admin_h,
        )
        assert reg.status_code == 201, reg.text
        customer_id = reg.json()["id"]
        assert reg.json()["ltv"] is None
        assert reg.json()["churn_risk"] is None

        link = client.put(
            f"/customers/{customer_id}/golden-identity",
            json={"golden_customer_id": golden_id},
            headers=admin_h,
        )
        assert link.status_code == 200, link.text

        assert (
            client.get("/customers/golden/page", headers=operator_h).json()["total"]
            == 1
        )
        assert (
            client.get("/customers/golden/summary", headers=operator_h).json()["total"]
            == 1
        )
        export_res = client.get("/customers/golden/export", headers=operator_h)
        assert export_res.status_code == 200
        assert golden_id in export_res.text

        # 3. Identity Match / Manual Review workflow
        queued = client.post(
            "/identity-reviews",
            json={
                "subject_reference": source_code,
                "candidate_references": ["CRM-CANDIDATE-999"],
                "confidence": 0.78,
                "reason": "Manual verification of synthetic candidate match",
            },
            headers=operator_h,
        )
        assert queued.status_code == 201
        review_id = queued.json()["id"]
        decided = client.post(
            f"/identity-reviews/{review_id}/decision",
            json={"decision": "keep_separate", "note": "Distinct synthetic profile"},
            headers=analyst_h,
        )
        assert decided.status_code == 200
        assert decided.json()["status"] == "resolved"

        # 4. Model Review (SoD) & Usage Approval
        record = {
            "customer_id": golden_id,
            "cutoff_at": cutoff.isoformat(),
            "prediction_date": cutoff.date().isoformat(),
            "model_version": "SINTETIS-e2e-churn-v1",
            "feature_set_version": "SINTETIS-e2e-feat-v1",
            "label_version": "SINTETIS-e2e-label-v1",
            "prediction_type": "CHURN",
            "producer_version": "SINTETIS-e2e-producer",
            "horizon_days": 90,
            "score": 0.72,
            "band": "HIGH",
            "propensity_purchase": 0.50,
            "propensity_renew": 0.40,
            "clv_amount": 3_200_000.0,
            "clv_tier": "GOLD",
            "lifecycle_stage": "AT_RISK",
            "reason_codes": ["PURCHASE_RECENCY_90D"],
            "contract_status": "SCHEMA_PARTIAL",
            "serving_ready": False,
            "approved": False,
            "is_simulated": True,
            "synthetic_label": SIMULATED_LABEL,
        }
        raw_lines = (json.dumps(record, sort_keys=True) + "\n").encode("utf-8")
        manifest = {
            "model_version": "SINTETIS-e2e-churn-v1",
            "feature_set_version": "SINTETIS-e2e-feat-v1",
            "label_version": "SINTETIS-e2e-label-v1",
            "prediction_type": "CHURN",
            "producer_version": "SINTETIS-e2e-producer",
            "development_only": True,
            "serving_ready": False,
            "approved": False,
            "prediction_id_produced": False,
            "rows": 1,
            "is_simulated": True,
            "synthetic_label": SIMULATED_LABEL,
            "output_sha256": {"records.jsonl": hashlib.sha256(raw_lines).hexdigest()},
        }
        imported = client.post(
            "/model-predictions/runs/import",
            json={"manifest": manifest, "records": [record]},
            headers=analyst_h,
        )
        assert imported.status_code == 201, imported.text
        run_id = imported.json()["id"]

        # Self-review blocked (SoD)
        assert (
            client.post(
                f"/model-predictions/runs/{run_id}/review",
                json={"decision": "reviewed", "review_note": "Self review attempt"},
                headers=analyst_h,
            ).status_code
            == 409
        )
        # Independent review by admin
        reviewed = client.post(
            f"/model-predictions/runs/{run_id}/review",
            json={
                "decision": "reviewed",
                "review_note": "Independent E2E smoke review",
            },
            headers=admin_h,
        )
        assert reviewed.status_code == 200
        # Analyst cannot grant usage approval (RBAC 403)
        assert (
            client.post(
                f"/model-predictions/runs/{run_id}/usage",
                json={
                    "approved": True,
                    "model_author": analyst_id,
                    "note": "Unauthorized analyst attempt",
                },
                headers=analyst_h,
            ).status_code
            == 403
        )
        # Admin grants usage approval
        usage = client.post(
            f"/model-predictions/runs/{run_id}/usage",
            json={
                "approved": True,
                "model_author": analyst_id,
                "note": "Authorized synthetic demo usage approval",
            },
            headers=admin_h,
        )
        assert usage.status_code == 200, usage.text

        # 5. Recommendation / NBA evaluation + summary
        nba = client.post(
            "/decisions/next-best-actions/evaluate",
            json={"customer_id": customer_id},
            headers=analyst_h,
        )
        assert nba.status_code == 201, nba.text
        nba_body = nba.json()
        assert nba_body["score_state"] == "SCORE_READY"
        assert nba_body["serving_ready"] is True
        assert nba_body["selected_action"] == "RETENTION_OUTREACH"
        assert nba_body["is_simulated"] is True

        summary = client.get("/decisions/summary", headers=analyst_h).json()
        assert summary["total_evaluated"] == 1
        assert summary["serving_ready_count"] == 1

        # 6. Campaign Approval & Offline Simulator
        camp = client.post(
            "/campaigns",
            json={
                "name": "SINTETIS E2E Retention Campaign",
                "target_segment": "AT_RISK",
                "channel": "email_sim",
                "ab_test_ratio": 90,
                "message_draft": "Halo Nadia, kami menyediakan perawatan khusus di Klinik Jakarta Selatan.",
                "nba_decision_id": nba_body["id"],
            },
            headers=cm_h,
        )
        assert camp.status_code == 201, camp.text
        campaign_id = camp.json()["id"]
        assert (
            client.post(f"/campaigns/{campaign_id}/launch", headers=cm_h).status_code
            == 409
        )
        assert (
            client.post(
                f"/campaigns/{campaign_id}/request-approval", headers=cm_h
            ).status_code
            == 200
        )
        assert (
            client.post(
                f"/campaigns/{campaign_id}/approve",
                headers=admin_h,
            ).status_code
            == 200
        )
        launched = client.post(f"/campaigns/{campaign_id}/launch", headers=cm_h)
        assert launched.status_code == 200, launched.text
        job_id = launched.json()["batch_job_id"]

        exec_result = worker_tasks.campaign_execution(
            {
                "campaign_id": campaign_id,
                "batch_job_id": job_id,
                "channel_simulator": True,
                "correlation_id": camp.json()["correlation_id"],
            }
        )
        assert exec_result["external_delivery"] is False
        assert exec_result["control_exposure_count"] == 0
        assert exec_result["targetable_count"] == 1

        # 7. Measurement, Monitoring, Forecasting & Audit Reconstruction
        meas = client.post(
            "/monitoring/measurements",
            json={
                "campaign_id": campaign_id,
                "metric_name": "incremental_revenue",
                "observed_value": 500_000.0,
                "incremental_value": 250_000.0,
                "source_mode": "simulated",
                "measurement_status": "COMPUTED",
            },
            headers=analyst_h,
        )
        assert meas.status_code == 201, meas.text

        dash = client.get("/monitoring/dashboard", headers=analyst_h)
        assert dash.status_code == 200
        assert len(dash.json()["campaign_measurements"]) >= 1

        metrics = client.get("/monitoring/metrics", headers=analyst_h)
        assert metrics.status_code == 200
        assert metrics.json()["total_evaluated"] == 1

        fc = client.get("/forecasts", headers=analyst_h)
        assert fc.status_code == 200
        fc_body = fc.json()
        assert fc_body["status"] == "COMPUTED_SCENARIOS"
        assert fc_body["label"] == "ASSUMPTION_ONLY"
        assert fc_body["is_simulated"] is True
        assert fc_body["model_status"]["has_usage_approved_model"] is True

        nba_corr_id = nba.headers["X-Correlation-ID"]
        recon = client.get(
            f"/governance/reconstruct/{nba_corr_id}",
            headers=admin_h,
        )
        assert recon.status_code == 200
        assert recon.json()["correlation_id"] == nba_corr_id
    finally:
        app.dependency_overrides.clear()
