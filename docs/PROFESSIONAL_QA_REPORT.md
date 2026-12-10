# VTEKI Customer Intelligence — Professional QA Report

- **Date**: 2026-12-10
- **Branch**: `marvin/forecasting-dashboard-ui-vteki-brand`
- **Base `origin/main` SHA**: `c9177ba`

---

## 1. Automated Quality Gates & Test Execution Results

| Suite / Gate | Command | Result | Notes |
| --- | --- | --- | --- |
| **Ruff Lint** | `.venv\Scripts\python.exe -m ruff check .` | **PASS** | 0 errors across repository |
| **Black Formatting** | `.venv\Scripts\python.exe -m black --check .` | **PASS** | 337 files compliant |
| **Mypy Type Check** | `.venv\Scripts\python.exe -m mypy services api worker --ignore-missing-imports` | **PASS** | 144 source files, 0 issues |
| **Security Allowlist** | `pytest -v tests/security/test_allowlist.py` | **PASS** | Verified no disallowed secrets/patterns |
| **Serverless Pool & Audit Retry** | `pytest -v tests/security/test_serverless_pool_config.py` | **PASS (17/17)** | Includes new `test_audit_middleware_retries_transient_pool_timeout` + 10/10 consecutive burst stress runs |
| **Golden Page, Bounded Roundtrips & Live Status** | `pytest tests/security/test_golden_page.py tests/security/test_golden_source_name_projection.py` + `test_golden_customers_reads_live_identity_status_over_stale_snapshot` | **PASS** | Verified `<= 6` SQL statements per 100 profiles, `REVIEW_REQUIRED` filter intact, live `APPROVED` status served |
| **Campaign Separation of Duties & Channel Guard** | `pytest tests/security/test_auth.py` (new + updated cases) | **PASS** | Self-approval rejected (`403`) on both `/campaigns/{id}/approve` and `/governance/campaigns/{id}/approval`; non-`_sim` channel rejected (`422`) |
| **Full Offline Backend Suite** | `DATABASE_URL=sqlite:///:memory: pytest --tb=short -q` | **PASS (2,408 passed, 29 skipped, 0 failed)** | 29 skipped are PostgreSQL-only tests (no local Postgres running) |
| **Frontend Typecheck & Build** | `cd web && npm run build` (`tsc -b && vite build`) | **PASS** | 1,594 modules transformed cleanly |
| **Playwright E2E — Forecasting Dashboard** | `npx playwright test e2e/source_revenue_forecast.spec.ts` | **PASS (13/13)** | KPI strip, Actual vs Forecast Trend, Monthly Breakdown, Backtest MAE, HTTP 408 timeout + retry recovery, non-zero SVG bounding boxes across `1440px`, `1366px`, `768px`, `375px`, 0 console errors |
| **GitHub Actions CI (Run `48542116853` — `0bf8603`)** | `Quality, Security and Backend Tests` | **PASS** | PostgreSQL 15 migrations, `0028→0027→0026→0027→0028` rollback, least-privilege runtime roles, Schemathesis coverage/fuzzing/stateful all PASS |
| **GitHub Actions CI (Run `48542116853` — `0bf8603`)** | `Frontend RBAC End-to-End Tests` | **4 FAIL → FIXED** | 71 passed, 4 failed due to 5xx detail override in `web/src/api.ts` & `whatsapp_sim` channel pattern in `api/campaigns.py`; both root causes fixed locally and pending fresh CI run on new commit |
| **Playwright E2E — Customer 360 Generator** | `npx playwright test e2e/customer360_generator_dataset.spec.ts` | **PASS (23/23)** | Pinned generator ZIP, pagination, CSV export, error handling |
| **Playwright E2E — Model Usage Permission** | `npx playwright test e2e/model_usage_permission.spec.ts` | **PASS (5/5)** | Admin grant/revoke, fail-closed governance, analyst restriction |
| **Playwright E2E — Module Completion** | `npx playwright test e2e/module_completion.spec.ts` | **PASS (9/9)** | Churn/CLV/Propensity display, nudge template, consent block, `AWAITING_OUTCOMES`, NBA reason codes |
| **Playwright E2E — Partial Loading, HTTP 500/503 & Per-Section Retry** | `npx playwright test e2e/partial_data_loading.spec.ts` | **PASS (12/12)** | All succeed, Golden-only fail, Monitoring-only fail, both fail, other section fail, all fail (full error state), 401 session expire, 403 no-logout/no-retry, network disconnect, per-section retry recovery (0 extra calls to other sections), retry failure preserves valid data, NBA + Model + Forecasting 503 simultaneous failure & independent recovery |
| **Backend NBA Single-Join N+1 Regression** | `pytest tests/security/test_auth.py -k test_list_nba_decisions_uses_single_join_without_n_plus_one` | **PASS** | `GET /governance/nba-decisions` reduced from 101 sequential queries to `<= 3` SELECTs (1 joined query + auth) |
| **Backend Source Revenue Forecast Suite** | `pytest tests/security/test_source_revenue_forecast.py` | **PASS (19/19)** | Verified provenance-keyed cache (engine + batch + live row count) & fail-closed checks including `test_insufficient_history_when_prior_year_months_are_missing` |
| **Backend HTTP 500/503 & Monitoring Health Regression** | `pytest tests/security/test_login_diagnostics.py tests/security/test_auth.py` | **PASS (7/7 targeted, 49/49 security suite)** | Verifies `503` + `Retry-After: 2` + `X-Request-ID`/`X-Correlation-ID` on pool timeout, safe `500` on unexpected error, and `not_configured` / `healthy` / `warning` monitoring status |
| **Playwright E2E — Live RBAC (`rbac.spec.ts`)** | `npx playwright test e2e/rbac.spec.ts` | **ENV-BLOCKED (8 tests)** | Requires live backend + PostgreSQL + `E2E_TEST_PASSWORD` (executed in GitHub Actions CI). Updated line 284–302 to validate FRD §4 creator self-approval disabled + independent admin approval. |
| **PostgreSQL Migrations / Rollback / Schemathesis** | CI jobs (`alembic upgrade head`, `verify_prediction_usage_migration_rollback.py`, Schemathesis) | **ENV-BLOCKED (Local)** | Local Windows host has no running PostgreSQL 15 instance; verified in GitHub Actions CI upon push. |

---

## 2. New Regression Tests Added

1. `tests/security/test_serverless_pool_config.py::test_audit_middleware_retries_transient_pool_timeout` — proves `AuditMiddleware.persist()` retries transient `SQLAlchemyTimeoutError` and persists the audit event without dropping it.
2. `tests/security/test_auth.py::test_campaign_rejects_non_simulator_channel` — proves `POST /campaigns` rejects `"email"` with `422`.
3. `tests/security/test_auth.py::test_governance_campaign_approval_blocks_self_approval` — proves `POST /governance/campaigns/{id}/approval` rejects creator self-approval with `403` and succeeds (`200`) for an independent admin approver.
4. `tests/security/test_auth.py::test_golden_customers_reads_live_identity_status_over_stale_snapshot` — proves `GET /customers/golden` returns live `APPROVED` status from `identity.golden_customers` when snapshot holds stale `PROVISIONAL`.
5. `web/e2e/rbac.spec.ts` — updated approval workflow to assert self-approval button is disabled for the creator and completed by an independent `admin` user.
