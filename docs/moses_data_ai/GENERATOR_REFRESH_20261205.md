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
