# Generator refresh as of 2026-12-05 + demo scoring (development only)

**Status:** offline artifacts, not run against Neon, not approved for serving. Data is
`generator/generate.py` output (synthetic), so every row has `is_simulated: true`.

## Package
- `python generator/generate.py --seed 20260906 --as-of-date 2026-12-05 --customers 50000`.
  The seed is not derived from the date (`--seed` default 20260906), so it is unchanged:
  same seed means the same customer/Golden IDs (resolver `mapping.csv` is byte-identical
  to the 20261203 package). Only dates shift (observation 2025-06-05..2026-12-05).
- Subset: `python -m scripts.prepare_synthetic_demo_package --customers 100`, then the
  resolver/customer360/segmentation commands from `fixtures/demo_packages/README.md`
  with `--cutoff-at 2026-12-05T23:59:59+07:00`.
- `fixtures/demo_packages/SINTETIS-demo100-20261205.zip` sha256
  `3f03f130d1a2eb39f7e3f9f49b56ec4f95982bed24ffd6b2d594ba4bafd94e56` (same 20-file layout).
- Batch id `159972783102139e427e8c3d86c4a398f750e56a866a043e934e90b4d9a09345` =
  `PostgresIngestionLoader.compute_batch_id(package/generation_manifest.json)`.
- Generator fix (commit 53e4105): SEASONAL December bursts add 0-4 days of jitter, so an
  early-December as-of produced 2,542 transactions after the as-of end and the full
  batch failed `BatchValidator` (`timestamp_outside_window`). Jitter is still drawn
  exactly as before; dates after the end are dropped. The as-of 2026-09-06 output stays
  byte-identical (all 10 CSV checksums match `inbound/2026-09-06`).

## Scores (`scripts/score_generator_refresh.py`)
Churn: Moses' fitted model `moses-fitted-churn-dev-1.0` (no retraining), the existing
reasons and `prediction_contract` producers. Propensity: saved isotonic calibrations;
retail_purchase30 -> `propensity_purchase`, renewal60 -> `propensity_renew`. Booking has
no model and is not produced. `lifecycle_stage` comes from `segments.csv` (frozen `lifecycle()`).
CLV: `frd_clv` = observed 12-month actual revenue + 12-month forward x empirical
retention for the customer's lifecycle segment. `clv_tier` is validator-accepted (FRD
BRONZE -> INSUFFICIENT_HISTORY); the FRD tier is in `clv_tier_frd`.

### Retention table (`clv_retention.py`, version clv-retention-lifecycle-12m-empirical-dev-1)
Full 50,640 Golden IDs, cutoff 2025-12-05 (the only cutoff with a complete 365-day outcome
window), outcome = at least one qualifying transaction in (C, C+365d]. Cells with fewer than 30 customers get no factor.

| Segment | n | retained | factor |
|---|---:|---:|---:|
| ACTIVE | 1510 | 1507 | 0.998 |
| AT_RISK | 732 | 580 | 0.792 |
| LOYAL | 2337 | 2337 | 1.000 |
| NEVER_TRANSACTED | 6557 | 6196 | 0.945 |
| NEW | 2927 | 2840 | 0.970 |
| OCCASIONAL | 2958 | 2476 | 0.837 |

Limitation: only 183 days of history precede that cutoff, so DORMANT/CHURNED do not
occur there. DORMANT customers therefore get no CLV (no default factor).

## Contract status
Rows stay `SCHEMA_PARTIAL` (raw uncalibrated churn, unapproved taxonomy, no
prediction_id). They become serving-eligible only via CR-DEMO-01: `is_simulated` on the run
and the row, independent review, `usage_approved`, and `VTEKI_ALLOW_SYNTHETIC_DEMO=true`.
Attribution: AWAITING_OUTCOMES.

## Stored-input score runs (`POST /dev/scores/runs`)

The development endpoint now reuses `score_generator_refresh.clv_for_customer` and
`enrich_record`, including FRD arithmetic, half-up rupiah rounding, and tier mapping.
Revenue comes only from explicit non-PII columns of `source.transactions`, scoped to
the requested batch and Golden customers through persisted
`identity.source_identity_mapping` with the snapshot's registry version. Missing or
mismatched mappings fail closed; neither source IDs nor Golden IDs are guessed.
The window is `(cutoff - 365 days, cutoff]`, with the same qualifying statuses and
business-fingerprint deduplication as `clv_retention.qualifying_transactions`.
Conflicting duplicate revenues fail closed rather than selecting an arbitrary value.

The aggregate-only retention table (no `_cohort` or customer rows) is bundled at
`api/dev_score_assets/retention_table.json`, byte-preserved by `.gitattributes` and
pinned to SHA256
`667fbbff9eb1cc8b5721a4ec9e8f955c54dc1a9608dc5310b5a3af9b8d9fe6d6`.
Its exact factors, not the rounded display values above, drive CLV. Missing factors
stay unavailable; insufficient history retains the offline observed-value semantics.
The scoring cutoff must be at or after the table's `outcome_end_at`
(`2026-12-05T23:59:59+07:00`, timezone-aware comparison); earlier cutoffs would use
retention outcomes from the future and fail with 409 before any run is created.
Runs remain `pending_review`, `usage_approved=null`, `serving_ready=false`; CLV does
not make raw churn contract-compliant or approve usage.

`tests/test_dev_score_runs.py` exercises synthetic SQLite inputs in CI. Its optional
local parity test reads the private `temp/opencode/generator-refresh-20261205`
artifacts without copying customer rows into the repo: 100 CLV records match, all
100 remain `SCHEMA_PARTIAL`, and frozen handoff validation passes 99, rejects 1
(`clv_amount_invalid`, `clv_tier_unknown`). Missing local artifacts skip only parity.
