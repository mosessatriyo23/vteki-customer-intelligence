# Revenue forecast from generator transactions (`GET /forecasts/revenue`)

Company-level baseline revenue forecast for 1–3 months, computed only from
`source.transactions` of one allowlisted, PUBLISHED generator batch. Shown on the
Dashboard as the panel **"Proyeksi pendapatan"** (replaces the empty
`ASSUMPTION_ONLY` placeholder chart). The legacy `GET /forecasts` campaign-scenario
status (`AWAITING_OUTCOMES`) is unchanged and is now labelled "Skenario kampanye".

## Request / access

`GET /forecasts/revenue?source_batch_id=<64 hex>&horizon_months=1..3` (also under `/api`).

| Role | Access | FRD 4.2 basis |
|---|---|---|
| admin, analyst, campaign_manager | 200 | Admin / Analis / Mgr Kampanye: Peramalan R |
| operator (LP/RM) | 403 (UI does not call it) | LP/RM: Peramalan – |
| unauthenticated | 401 (UI logs out) | |

Errors are never rendered as numbers: 404 = batch not allowlisted / not found / no rows;
409 = provenance inconsistent or **insufficient history**; 422 = bad parameters.

## Batch allowlist

`api/source_forecast_scope.py` is the single backend source. Default allowlist =
`96c661afeeadbafd9e892ef0c271e30beac5f5d4ca9dbafc962e5f4d2a43d1ea`
(`PostgresIngestionLoader.compute_batch_id` of
`fixtures/demo_packages/SINTETIS-demo100-20261203.zip`; a test recomputes it).
Override with `FORECAST_SOURCE_BATCH_ALLOWLIST` (comma-separated). A malformed value
yields an empty allowlist (endpoint returns 404), never a wider one. The check runs
before any DB read. There is no "latest batch" fallback. The web app pins the same id in
`web/src/generatorDataset.ts` and rejects responses for any other batch.

The batch must also be PUBLISHED, from a known generator, with manifest/cutoff/checksums
consistent with the recomputed batch id, and the DB row count must equal the manifest's.

## Data rules

* Revenue = `actual_revenue` (already net of refunds). **Revenue, not profit.**
* Qualifying: `status ∈ {COMPLETED, PARTIAL_REFUND}` with a customer reference,
  deduplicated by the same business fingerprint as `services/data/segmentation/snapshot.py`.
  Conflicting duplicates → 409.
* Months in Asia/Jakarta time. Months not fully inside the manifest observation window are
  `PARTIAL` and are not used. A complete month without qualifying rows is `NO_DATA`
  (`revenue: null`), never zero.

## Method (`source-baseline-v1`, `services/decision/forecasting/source_baseline.py`)

Follows TRD 12.6:

1. **Seasonal naive** (required baseline): forecast(m) = revenue(m − 12 months).
2. **Moving average of 3 months** (challenger): mean of the last 3 complete months, flat
   across the horizon.
3. **Rolling-origin backtest**: for every complete month with revenue > 0 and every horizon
   h = 1..H, both methods forecast it from origin t−h. Only points where both methods can
   forecast are used. MAE and MAPE are reported.
4. The challenger is released only if it has ≥ 3 backtest points and a lower MAE than
   seasonal naive. Otherwise seasonal naive is used. If seasonal naive cannot be computed
   (year-ago months missing), the endpoint returns **409 insufficient history**.
5. **Range** = point ± the largest absolute backtest error of the selected method (low
   clipped at 0). This is an empirical range, not a statistical confidence interval.
   With < 3 backtest points no range is shown.
6. Deterministic: `forecast_id` = SHA-256 of inputs; the same inputs give the same output.

Result on the generator batch (derived in the tests from the ZIP, not hardcoded): input
window 2025-04..2026-08, challenger MA3 wins on 12 backtest points, horizon 2026-09..11.

## Database grants (`scripts/runtime_roles.sql`)

Column-level SELECT only; no PII (names/phones/e-mails) and no raw payloads:

```sql
GRANT USAGE ON SCHEMA source, stg TO vteki_api_runtime;
GRANT SELECT (source_customer_ref, source_system, branch_code, channel_code,
              transaction_datetime, gross_amount, discount_amount, net_amount,
              status, actual_revenue, source_batch_id)
    ON source.transactions TO vteki_api_runtime;
GRANT SELECT (batch_id, schema_version, seed, as_of_date, manifest_payload,
              table_checksums, status, row_counts, published_at)
    ON stg.ingestion_batches TO vteki_api_runtime;
```

`source_customer_ref` is a pseudonymous CRM id used only in the dedup fingerprint.
Column grants cannot restrict rows, so the batch allowlist is an API control, not a DB
control. CI ("Verify PostgreSQL Runtime Role Permissions") asserts these exact column
grants, no table-wide privilege, and no access to `crm_customers.phone_raw/email_raw` or
`stg.ingestion_raw_rows.payload`. **Not applied to Neon by this change.**

## FRD / TRD coverage

Met: FR-FCT-001 company-level 1–3 month forecast; method, input window, limitations,
"based on synthetic data" and range shown; reproducible; insufficient history is reported,
not zero-filled; seasonal naive baseline + challenger released only after a backtest with
MAE/MAPE (TRD 12.6); FRD 14.2 rule 3 (revenue labelled, profit out of scope) and rule 4;
RBAC per FRD 4.2.

Not met:

* **Segment-level forecast** (FR-FCT-001, W-10) and listing segments excluded for short
  history. The response says `segments.status = NOT_AVAILABLE`.
* **Seasonality and trend** are only covered through seasonal naive. With ~17 months of
  history (TRD asks for 12–18 months plus a seasonal index), no Holt-Winters or
  month-dummy regression challenger.
* **Statistical interval**: the range is an empirical backtest range (FRD Q-07 still open).
* **FR-FCT-002 campaign scenario** row (needs completed experiments); none is shown.
* **Persistence and audit**: no `msr` forecast table and no `FORECAST_GENERATED` audit
  event. The forecast is computed on read; `forecast_id` is a deterministic hash, and the
  request is still covered by the standard API audit middleware.
* "Every number clickable to its definition" (FRD 14.2 rule 6): definitions are shown inline.
