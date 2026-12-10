# VTEKI Customer Intelligence — Database & Migration Guide

## 1. Schema Organization (PostgreSQL 15 / Neon)
- `core`: Users, roles, user_roles, customers, campaigns, batch_jobs, audit_events.
- `stg`: `ingestion_batches` (manifest checksums, row counts, `PUBLISHED` status).
- `source`: Raw source tables (`source.crm_customers`, `source.transactions`, etc.; column-level grants without PII for API runtime).
- `identity`: `golden_customers`, `source_identity_mapping`, `registry_versions`, `review_queue`, `review_audit_log`.
- `customer360` & `segmentation`: `profile_snapshots`, `rfm_lifecycle_snapshots`.
- `ml`, `dec`, `act`, `msr`, `gov`: Model prediction runs/records, drift metrics, NBA decisions, decision traces, campaign measurements, human overrides, pipeline runs.

## 2. Connection Pooling & Session Lifecycle (`api/database.py`)
- Serverless mode (`VERCEL=1` or `SERVERLESS=1`): `DB_POOL_SIZE=1`, `DB_MAX_OVERFLOW=0`, `pool_timeout=15`, `pool_recycle=60`, `pool_pre_ping=True`, `connect_args={"connect_timeout": 10}`.
- `get_db()` yields a session and explicitly executes `session.rollback()` on any unhandled exception before closing and returning the connection to the pool.
- Query optimizations verified by regression tests:
  - `GET /customers/golden` (`api/golden_customers.py`): `<= 6` SQL statements per 100 profiles (batched enrichment + `LEFT OUTER JOIN identity.golden_customers` for live `APPROVED` status).
  - `GET /governance/nba-decisions` (`api/governance.py`): `<= 3` SELECT statements (single `JOIN` eliminating 100x N+1 loop).
  - `GET /monitoring/dashboard` (`api/monitoring.py`): 4 sub-queries isolated with `db.begin_nested()` savepoints.

## 3. Migrations & Rollback (Alembic)
- Single Alembic head enforced in CI (`alembic upgrade head`).
- Verified rollback sequence in CI (`scripts/verify_prediction_usage_migration_rollback.py`): `0028 → 0027 → 0026 → 0027 → 0028`.
- **Backup & Restore Status**: Automated Neon PITR backup policy and documented restore drill remain an operational blocker to be completed by the Neon project owner before production launch.
