
-- Runtime database roles for VTEKI.
-- Run as PostgreSQL administrator after Alembic migrations.
-- Passwords must be configured separately; never store them here.

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_roles WHERE rolname = 'vteki_api_runtime'
    ) THEN
        CREATE ROLE vteki_api_runtime NOLOGIN;
    END IF;

    IF NOT EXISTS (
        SELECT 1 FROM pg_roles WHERE rolname = 'vteki_worker_runtime'
    ) THEN
        CREATE ROLE vteki_worker_runtime NOLOGIN;
    END IF;

    IF NOT EXISTS (
        SELECT 1 FROM pg_roles WHERE rolname = 'vteki_api'
    ) THEN
        CREATE ROLE vteki_api LOGIN;
    END IF;

    IF NOT EXISTS (
        SELECT 1 FROM pg_roles WHERE rolname = 'vteki_worker'
    ) THEN
        CREATE ROLE vteki_worker LOGIN;
    END IF;
END
$$;

-- Runtime accounts must not own database objects or create schemas.
ALTER ROLE vteki_api NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION;
ALTER ROLE vteki_worker NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION;

GRANT vteki_api_runtime TO vteki_api;
GRANT vteki_worker_runtime TO vteki_worker;

-- API schema access.
GRANT USAGE ON SCHEMA
    core, act, dec, gov, feat, ml, msr, stg,
    identity, customer360, segmentation
TO vteki_api_runtime;

-- Authentication and customer operations.
GRANT SELECT, INSERT, UPDATE ON
    core.users,
    core.user_roles,
    core.customers,
    core.identity_reviews
TO vteki_api_runtime;

GRANT SELECT ON core.roles TO vteki_api_runtime;

-- Campaigns and background job submission.
GRANT SELECT, INSERT, UPDATE ON
    act.campaigns,
    act.batch_jobs
TO vteki_api_runtime;

-- NBA reads recent contacts to enforce contact-frequency policies.
GRANT SELECT ON act.campaign_contact_history TO vteki_api_runtime;

-- Campaign message versions (FR-NDG-003, migration 0030): the API inserts
-- versions and records reviews only. Body and provenance columns are not
-- granted for UPDATE and are also protected by a PostgreSQL trigger.
GRANT SELECT, INSERT ON act.campaign_message_versions TO vteki_api_runtime;
GRANT UPDATE (status, reviewed_by, reviewed_at, review_reason)
    ON act.campaign_message_versions TO vteki_api_runtime;
GRANT USAGE ON SEQUENCE act.campaign_message_versions_id_seq TO vteki_api_runtime;

-- Decisions and human overrides.
GRANT SELECT, INSERT, UPDATE ON
    dec.nba_decisions,
    dec.human_overrides
TO vteki_api_runtime;

-- Audit is append-only: SELECT and INSERT only.
GRANT SELECT, INSERT ON gov.audit_event TO vteki_api_runtime;

GRANT SELECT, INSERT ON gov.decision_traces TO vteki_api_runtime;

-- Customer provenance and monitoring.
GRANT SELECT ON feat.customer_features TO vteki_api_runtime;

GRANT SELECT, INSERT ON ml.model_drift_metrics TO vteki_api_runtime;

-- Moses review data is persisted by migrations and accessed through API routes.
GRANT SELECT, INSERT, UPDATE ON
    ml.prediction_review_runs
TO vteki_api_runtime;
GRANT SELECT, INSERT ON
    ml.prediction_review_records
TO vteki_api_runtime;

GRANT SELECT, INSERT ON msr.campaign_measurements TO vteki_api_runtime;

-- Forecast runs (FR-FCT-001, migration 0031) are append-only: no UPDATE/DELETE.
GRANT SELECT, INSERT ON msr.forecast_runs TO vteki_api_runtime;
GRANT USAGE ON SEQUENCE msr.forecast_runs_id_seq TO vteki_api_runtime;

-- Campaign outcomes (FR-ATR-001, migration 0032) are append-only: no UPDATE/DELETE.
GRANT SELECT, INSERT ON msr.campaign_outcomes TO vteki_api_runtime;
GRANT USAGE ON SEQUENCE msr.campaign_outcomes_id_seq TO vteki_api_runtime;

GRANT SELECT ON stg.pipeline_runs TO vteki_api_runtime;

-- Read-only access for identity and customer 360 views.
GRANT SELECT ON ALL TABLES IN SCHEMA
    identity, customer360, segmentation
TO vteki_api_runtime;

-- Identity review decisions and Golden approval (api/identity_resolution.py).
-- History and audit tables are append-only; UPDATE is limited to decision columns.
GRANT UPDATE (status, reviewer_id, reviewer_note, decided_at)
    ON identity.review_queue TO vteki_api_runtime;
GRANT UPDATE (status, updated_at, merged_into_golden_id)
    ON identity.golden_customers TO vteki_api_runtime;
GRANT UPDATE (golden_customer_id, assignment_type, assigned_at)
    ON identity.source_identity_mapping TO vteki_api_runtime;
GRANT INSERT ON
    identity.identity_mapping_history,
    identity.review_decision_history,
    identity.review_audit_log
TO vteki_api_runtime;
GRANT USAGE ON ALL SEQUENCES IN SCHEMA identity TO vteki_api_runtime;

-- Minimal read-only name projection for Golden Customer 360 (no phone/email PII).
GRANT USAGE ON SCHEMA source TO vteki_api_runtime;
GRANT SELECT (crm_customer_id, full_name, source_batch_id)
    ON source.crm_customers TO vteki_api_runtime;

-- Source revenue forecast (GET /forecasts/revenue, api/source_revenue.py).
-- Exact columns read; no names, phones, e-mails, item lines or write privileges.
-- source_customer_ref is a pseudonymous CRM id used only for the qualification/dedup
-- fingerprint. Column grants cannot restrict rows: the batch allowlist is enforced
-- in the API (api/source_forecast_scope.py), not by the database.
GRANT SELECT (source_customer_ref, source_system, branch_code, channel_code,
              transaction_datetime, gross_amount, discount_amount, net_amount,
              status, actual_revenue, source_batch_id)
    ON source.transactions TO vteki_api_runtime;
GRANT SELECT (batch_id, schema_version, seed, as_of_date, manifest_payload,
              table_checksums, status, row_counts, published_at)
    ON stg.ingestion_batches TO vteki_api_runtime;

-- Ingestion status (api/ingestion_status.py): the remaining summary columns and
-- row counts per table. The raw payload column is not granted (may hold PII).
GRANT SELECT (loaded_at, rejection_reasons)
    ON stg.ingestion_batches TO vteki_api_runtime;
GRANT SELECT (batch_id, table_name)
    ON stg.ingestion_raw_rows TO vteki_api_runtime;

-- NBA / nudge source loaders (api/decision_inputs.py SOURCE_COLUMNS_READ).
-- Exact columns only: consent/case/membership status and timestamps, join date,
-- branch and catalogue attributes, and item lines' item codes. No phone, email,
-- address, capture source or raw payload. Rows are scoped in the API by the
-- approved Golden -> source mapping, not by the database.
GRANT SELECT (source_consent_id, source_customer_ref, purpose, channel_code,
              state, captured_at, expires_at)
    ON source.consent_events TO vteki_api_runtime;
GRANT SELECT (source_case_id, source_customer_ref, category, severity, status,
              opened_at, closed_at)
    ON source.service_cases TO vteki_api_runtime;
GRANT SELECT (join_date, preferred_branch_code)
    ON source.crm_customers TO vteki_api_runtime;
GRANT SELECT (source_customer_ref, expires_at)
    ON source.membership_events TO vteki_api_runtime;
GRANT SELECT (source_transaction_id)
    ON source.transactions TO vteki_api_runtime;
GRANT SELECT (source_transaction_id, item_code)
    ON source.transaction_items TO vteki_api_runtime;
GRANT SELECT (item_code, item_type, category, availability_flag, status)
    ON source.catalogue_items TO vteki_api_runtime;
GRANT SELECT (branch_code, branch_name)
    ON source.branches TO vteki_api_runtime;

-- Customer 360 consent view (api/golden_consent.py CONSENT_C360_COLUMNS): the
-- columns above plus the batch id, used to scope consent rows to the batch in
-- which the source ID was mapped to the Golden customer. Not PII.
GRANT SELECT (source_batch_id)
    ON source.consent_events TO vteki_api_runtime;

-- Worker schema access for campaign execution and Moses score reads.
GRANT USAGE ON SCHEMA core, act, gov, ml, msr, stg TO vteki_worker_runtime;

-- Worker reads customers for simulated campaign execution.
GRANT SELECT ON core.customers TO vteki_worker_runtime;
GRANT SELECT ON core.users TO vteki_worker_runtime;

-- Worker loads an approved campaign and its reviewed prediction inputs.
GRANT SELECT ON act.campaigns TO vteki_worker_runtime;
GRANT SELECT ON
    ml.prediction_review_runs,
    ml.prediction_review_records
TO vteki_worker_runtime;

-- Worker sends only the latest APPROVED message version (never a draft).
GRANT SELECT ON act.campaign_message_versions TO vteki_worker_runtime;

-- Worker resolves approved Golden Customer references for campaign execution
-- (api.decision_inputs.load_approved_customer_golden_refs). Read-only, two tables.
GRANT USAGE ON SCHEMA identity TO vteki_worker_runtime;
GRANT SELECT ON
    identity.golden_customers,
    identity.source_identity_mapping
TO vteki_worker_runtime;

-- Worker re-evaluates each customer before sending, through the same loaders as
-- the API (api/decision_inputs.py SOURCE_COLUMNS_READ). Same exact columns: no
-- phone, email, address or raw payload.
GRANT USAGE ON SCHEMA source TO vteki_worker_runtime;
GRANT SELECT (source_consent_id, source_customer_ref, purpose, channel_code,
              state, captured_at, expires_at)
    ON source.consent_events TO vteki_worker_runtime;
GRANT SELECT (source_case_id, source_customer_ref, category, severity, status,
              opened_at, closed_at)
    ON source.service_cases TO vteki_worker_runtime;
GRANT SELECT (crm_customer_id, full_name, join_date, preferred_branch_code)
    ON source.crm_customers TO vteki_worker_runtime;
GRANT SELECT (source_customer_ref, expires_at)
    ON source.membership_events TO vteki_worker_runtime;
GRANT SELECT (source_transaction_id, source_customer_ref)
    ON source.transactions TO vteki_worker_runtime;
GRANT SELECT (source_transaction_id, item_code)
    ON source.transaction_items TO vteki_worker_runtime;
GRANT SELECT (item_code, item_type, category, availability_flag, status)
    ON source.catalogue_items TO vteki_worker_runtime;
GRANT SELECT (branch_code, branch_name)
    ON source.branches TO vteki_worker_runtime;

-- Worker checks contact frequency and persists contacts produced by simulation.
GRANT SELECT, INSERT ON act.campaign_contact_history TO vteki_worker_runtime;

-- Worker persists measured outcomes, including explicit pending/null results.
GRANT SELECT, INSERT, UPDATE ON msr.campaign_measurements TO vteki_worker_runtime;

-- Worker claims, retries, recovers and completes batch jobs.
GRANT SELECT, INSERT, UPDATE ON act.batch_jobs TO vteki_worker_runtime;

-- Worker reads audit summaries and appends audit events.
GRANT SELECT, INSERT ON gov.audit_event TO vteki_worker_runtime;

-- Scheduler creates and updates pipeline run records.
GRANT SELECT, INSERT, UPDATE ON stg.pipeline_runs TO vteki_worker_runtime;

-- Sequence access required for INSERT operations.
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA
    core, act, dec, gov, ml, msr
TO vteki_api_runtime;

GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA
    act, gov, msr, stg
TO vteki_worker_runtime;

-- Explicitly prohibit audit mutation.
REVOKE UPDATE, DELETE, TRUNCATE ON gov.audit_event
    FROM vteki_api_runtime, vteki_worker_runtime;

-- Runtime accounts must not have DDL privileges.
REVOKE CREATE ON SCHEMA
    core, act, dec, gov, feat, ml, msr, stg,
    identity, customer360, segmentation
FROM vteki_api_runtime;

REVOKE CREATE ON SCHEMA core, act, gov, ml, msr, stg
FROM vteki_worker_runtime;
