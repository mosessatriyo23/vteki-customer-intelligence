# Worker Staging Handoff — Simulated Campaign (Thursday 2026-12-10)

Owner: James. Scope: run the existing standalone worker against **owned staging** to
process one simulated campaign. **No outbound delivery** of any kind.

This document prepares the run; it does not claim the run happened. Record real
evidence (job IDs, statuses, correlation ID) only after James executes it.

## ⚠️ Change notice — roles SQL needs authorized application

`scripts/runtime_roles.sql` now grants the worker runtime role read-only access to
exactly two identity tables:

```sql
GRANT USAGE ON SCHEMA identity TO vteki_worker_runtime;
GRANT SELECT ON identity.golden_customers, identity.source_identity_mapping
TO vteki_worker_runtime;
```

Why: `worker/tasks.py::campaign_execution` calls
`api.decision_inputs.load_approved_customer_golden_refs`, which joins
`identity.golden_customers` and `identity.source_identity_mapping`. Before this
change the worker role had no `identity` schema USAGE, so a least-privilege worker
would fail with a permission error at that call. No other identity table, no
INSERT/UPDATE/DELETE, and no CREATE is granted.

**Update 2026-12-28:** these two grants alone were not enough. The same job then
failed on `source.consent_events`, because it re-checks consent, complaints and
eligibility before sending. `scripts/runtime_roles.sql` now also grants the worker
`SELECT` on the exact source columns in `api/decision_inputs.py::SOURCE_COLUMNS_READ`
(no phone, email or raw payload). With them the job completed on local PostgreSQL 15
as `vteki_worker`: `sent_count` 1, simulated. Staging has not been run.

This change is **not applied anywhere** by this branch. A database administrator
authorized for staging must apply `scripts/runtime_roles.sql` (after Alembic
migrations) before the worker run. Until then, expect the campaign job to fail
with a permissions error under the `vteki_worker` login.

## Architecture boundary

- Vercel hosts the API and web only (`vercel.json` builds `api/index.py` and
  `web/`). Vercel serverless functions are **not** a durable worker; nothing
  there processes `act.batch_jobs`.
- The worker stays an **external long-running process** (`python -m worker`),
  e.g. a Render worker (`render.yaml` service `vteki-worker`), `Dockerfile.worker`,
  or a terminal James controls.
- `POST /campaigns/{id}/launch` only enqueues a `campaign_execution` job. Until the
  external worker claims it, the job stays `queued` and the campaign shows
  `Active` — that is **not** evidence of execution.

## Security: separate worker credential

- The worker must connect as the `vteki_worker` login (member of
  `vteki_worker_runtime`), **not** the API login and **not** the database
  owner/migration account.
- Passwords are set out-of-band by the administrator; never in repo files.
- Do not paste connection strings or secrets into tickets, logs, or chat.

## Preflight checklist (staging)

1. Code at the merged commit containing this change; Python 3.12+ with
   `python -m pip install -r requirements.txt`, run from the repository root.
   Inject environment variables securely before starting: the CLI does not load
   a `.env` file itself. Confirm API and worker refer to the same owned staging
   database; review existing queued jobs first (there is no kind/job-ID filter).
2. Migrations applied with the owner/migration credential:
   `alembic upgrade head` (uses `MIGRATION_DATABASE_URL`, see `migrations/env.py`).
   The worker itself does not run migrations.
3. Authorized admin applies `scripts/db_permissions.sql` then
   `scripts/runtime_roles.sql` (see `docs/james_platform/RUNBOOK_GATE_C.md`).
4. Admin sets the `vteki_worker` password out-of-band.
5. Optional admin verification (read-only), same as the CI step
   "Verify PostgreSQL Runtime Role Permissions":
   `has_schema_privilege('vteki_worker','identity','USAGE')`,
   `has_table_privilege('vteki_worker','identity.golden_customers','SELECT')`,
   `has_table_privilege('vteki_worker','identity.source_identity_mapping','SELECT')`
   all true; `has_schema_privilege('vteki_worker','identity','CREATE')` false.

## Worker environment variables (names only)

| Variable | Required | Notes |
|---|---|---|
| `DATABASE_URL` | yes | Staging URL using the **`vteki_worker`** login. `POSTGRES_URL` is a fallback name read by `api/config.py`. |
| `PIPELINE_INTERVAL_MINUTES` | no (default 15) | Scheduler interval for the `audit_summary` pipeline step. |
| `PREDICTION_IMPORT_ROOT` | only for `prediction_import` jobs | Not needed for a campaign run. |
| `JWT_SECRET` | listed in `render.yaml` for the worker | Not used by the campaign handler path; configure per existing deployment practice. |

Do not set `VERCEL=1` or `SERVERLESS=1` for the worker process.

## Commands (existing CLI, `worker/__main__.py`)

```text
python -m worker --once          # process at most one available job, then exit
python -m worker                 # long-running loop (poll default 2.0 s)
python -m worker --poll-seconds 5
```

Recommended for Thursday: `python -m worker --once` after the job is queued, so a
single claim can be observed. `--once` may claim any oldest available job, not
necessarily this campaign, or exit without claiming anything if none is ready.
A successful CLI exit is not completion evidence: inspect the job record. Retries
are delayed with exponential backoff (up to 300 seconds), maximum three attempts
for campaign launches. Note: the long-running mode also starts the
APScheduler `audit_summary` pipeline (writes `stg.pipeline_runs`); `--once` does not.

## Campaign flow (API, campaign_manager or admin role)

Valid simulator channel strings: `email_sim`, `sms_sim`, `push_sim`. Any channel not
ending in `_sim` is rejected by `services/decision/campaign/pipeline.py`
(`run_campaign`), and the worker rejects payloads without `channel_simulator: true`.

| Step | Endpoint | Expected status |
|---|---|---|
| Create | `POST /campaigns` (needs `message_draft` for approval) | `Draft` |
| Request approval | `POST /campaigns/{id}/request-approval` | `PendingApproval` |
| Approve (human) | `POST /campaigns/{id}/approve` | `Approved`, `approved_by` + `approved_at` set |
| Launch | `POST /campaigns/{id}/launch` | `Active`; response includes `batch_job_id`; job `queued` |
| Worker | `python -m worker --once` | job `running` → `completed` (or `queued` retry / `failed`) |

Launch before approval returns `409`. Analyst role cannot approve (`403`).

## Evidence to capture (after the run, no PII)

- `GET /campaigns` → `latest_execution` `{job_id, status, attempts, result}` and
  `latest_measurement`.
- `GET /jobs/{batch_job_id}` → `status`, `attempts`, `last_error` (error code +
  `diagnostic_id` only).
- Job `result`: `delivery_mode == "simulated"`, `external_delivery == false`,
  `audience_size`, `sent_count`, `identity_mapping_skipped_count`,
  `measurement_status`.
- `GET /audit/decision-trace/{correlation_id}` → events including
  `campaign.created`, `campaign.submitted_for_approval`, `campaign.approved`,
  `campaign.launched`, `batch.started`, `batch.completed`, `campaign.executed`.
- Record only IDs, statuses, counts, and the correlation ID. Do not record
  customer names, emails, phones, or customer codes.

## Interpreting results honestly

- **Zero targets is a legitimate completion.** If no non-demo customer in the
  segment has an exact APPROVED Golden mapping, the job completes with
  `audience_size == 0`, `identity_mapping_skipped_count` = skipped customers. A
  `campaign.identity_mapping_skipped` audit event appears only if that count is
  nonzero (an empty segment has no such event). NBA may also select
  `NO_ACTION`, giving `sent_count == 0`. This is not a failure.
- **No outcomes ⇒ null, not fabricated.** With no outcome data the worker writes
  `msr.campaign_measurements` with `metric_name = "campaign_outcomes"`,
  `observed_value = NULL`, `incremental_value = NULL`,
  `measurement_status = "AWAITING_OUTCOMES"`, `source_mode = "simulated"`, plus a
  `campaign.measurement_awaiting_outcomes` audit event. Do not report uplift or
  conversions from this run.
- Unknown consent never grants delivery (worker passes `UNKNOWN` global consent).
- `Active` campaign status alone does not prove the worker ran.

## Failure triage

- `WORKER_JOB_FAILED` plus permission-denied details in restricted worker logs:
  verify effective worker privileges and authorized roles application. Do not
  switch to the owner credential to bypass the failure.
- The real CLI wraps child-handler errors in `RuntimeError`, so even invalid
  campaign input may appear as `WORKER_JOB_FAILED`; use diagnostic/correlation IDs
  to investigate privately rather than interpreting that code alone.
- A job remaining `queued` may indicate no connected worker, another job ahead of
  it, or retry backoff. Verify database identity, attempts and availability.
- Do not repeatedly launch or edit database rows manually to force success.
  Stop the external process after the controlled run; retain sanitized evidence.

## Local verification (2026-12-07)

Base: fetched `origin/main` at `b6c77f0`. A static permission regression failed
before the grants and passed afterward. The existing CI PostgreSQL runtime-role
checks were extended for identity USAGE, the two SELECT grants, and absence of
identity CREATE/write/unrelated table grants. Those SQL checks were **not run**
here; effective PostgreSQL permissions and the standalone staging process remain
James/admin verification gates.

- `pytest -q tests/security tests/worker tests/test_decision_inputs.py`: **178 passed**.
- `pytest -q tests/worker tests/test_decision_inputs.py tests/security/test_allowlist.py tests/decision/test_campaign_pipeline.py`: **83 passed** (overlaps above).
- Ruff lint/format for the new test, YAML parse, and `git diff --check`: passed.
- Existing campaign lifecycle test uses SQLite with an inline executor. These
  local tests do not prove the staging process, PostgreSQL grants or Vercel
  deployment worked. No full-suite or live PostgreSQL claim is made.

## Out of scope / not done here

- No SQL, cloud, or credential actions were executed while preparing this.
- No new schema, no sandbox persistence, no frozen serving/contract changes.
- No live delivery provider exists or is permitted.
