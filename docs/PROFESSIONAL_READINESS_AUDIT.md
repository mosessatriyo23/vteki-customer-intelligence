# VTEKI Customer Intelligence — Professional Readiness Audit

- **Audit Date**: 2026-12-10
- **Repository**: `mosessatriyo23/vteki-customer-intelligence`
- **Base `origin/main` SHA**: `c9177ba` (`Merge pull request #126 from mosessatriyo23/docs/handoff-christ-20261209`)
- **Working Branch**: `marvin/forecasting-dashboard-ui-vteki-brand`

---

## 1. Executive Summary

VTEKI Customer Intelligence has a solid core architecture (FastAPI + SQLAlchemy 2.0 + Alembic + PostgreSQL/Neon + React 19/Vite/TypeScript + standalone worker + V-TEKI Design System) and strong baseline automated test coverage (`2,408` offline backend tests passing, `ruff`/`black`/`mypy` clean, frontend production build clean). However, the audit identified specific, evidence-backed engineering, governance, data-integrity, UI/UX, and operational gaps that must be addressed before claiming enterprise/production readiness.

---

## 2. Audit Findings by Layer

### A. Backend & Engineering Stability

| Area | Current State (Verified) | Risk / Impact | Priority | Affected Files |
| --- | --- | --- | --- | --- |
| **Audit Persistence under Serverless Pool Bursts** | `AuditMiddleware` offloads writes via `run_in_threadpool` under `CancelScope(shield=True)`, but `persist()` catches all exceptions and drops the audit record on the first transient `sqlalchemy.exc.TimeoutError` or SQLite lock error. | **High** — Under `DB_POOL_SIZE=1, DB_MAX_OVERFLOW=0` burst load, transient pool contention can silently drop append-only audit rows. | **P1** | `api/audit.py`, `tests/security/test_serverless_pool_config.py` |
| **Campaign Approval Separation of Duties (FRD §4)** | `POST /campaigns/{id}/approve` and `POST /governance/campaigns/{id}/approval` check role (`admin`, `campaign_manager`) but do **not** reject `campaign.created_by == actor.id`. | **High** — Campaign creators can self-approve their own campaigns, violating FRD §4 governance control. | **P1** | `api/campaigns.py`, `api/governance.py` |
| **Campaign Channel Validation (NFR-10)** | `CampaignCreate.channel` accepts any 2–32 char string (e.g., `"email"`), whereas the worker strictly enforces simulator channels (`email_sim`, `sms_sim`, `push_sim`). | **Medium** — Invalid non-simulator channels pass API creation and fail asynchronously at execution time. | **P1** | `api/campaigns.py` |
| **Authentication & RBAC** | JWT HS256 (`ACCESS_TOKEN_TTL=30m`), bcrypt (12 rounds with SHA-256 pre-hash), login rate-limiting (5 attempts / 60s window / 60s lockout), explicit `require_roles(...)` on endpoints. | **Low** — Solid baseline; requires regression coverage for separation of duties. | **P2** | `api/security.py`, `api/auth.py` |
| **Error Handling & OpenAPI** | `SafeExceptionMiddleware` strips stack traces/secrets; `GovernanceFastAPI` normalizes `/api/*` and documents 400/401/403/404/409 responses. | **Low** — Healthy. | **P3** | `api/main.py`, `api/diagnostics.py` |

### B. Data Integrity & Model Governance

| Area | Current State (Verified) | Risk / Impact | Priority | Affected Files |
| --- | --- | --- | --- | --- |
| **Customer 360 Identity Status Freshness** | `api/golden_customers.py` serves `profile.identity_status` directly from `customer360.profile_snapshots`, which can remain `PROVISIONAL` even after `identity.golden_customers.identity_status` is updated to `APPROVED`. | **Medium** — UI displays stale `PROVISIONAL` status when Golden identity is already approved. | **P1** | `api/golden_customers.py` |
| **Model Usage Fail-Closed Governance** | `api/model_predictions.py` & `api/customer_prediction.py` enforce `usage_approved=True` before serving scores, and restrict model scores to `admin` and `analyst`. Run #1 review/approval was executed by an agent per project owner instruction, **not** an independent human reviewer (`docs/HANDOFF_CHRIST_20261209.md`). | **High (Organizational Blocker)** — Independent human peer review & business sign-off remain required for production use. | **Blocker** | `api/model_predictions.py`, `api/customer_prediction.py` |
| **Open Business Decisions** | Churn horizon (90 vs 180 days), `WIN_BACK` definition, NBA EV parameters, and CLV tier (`BRONZE` vs frozen validator) remain undecided by business stakeholders. | **Medium (Business Blocker)** — Cannot be hardcoded unilaterally. | **Blocker** | `docs/HANDOFF_CHRIST_20261209.md` |

### C. Frontend & UI/UX

| Area | Current State (Verified) | Risk / Impact | Priority | Affected Files |
| --- | --- | --- | --- | --- |
| **Design System & Brand Alignment** | Official V-TEKI tokens (`Inter`, `Bodoni Moda`, Navy `#051c2c`, Electric Blue `#2251ff`, Teal `#0e7c86`) in `web/src/styles/tokens.css`. | **Low** — Consistent across shell and Forecasting Dashboard. | **P3** | `web/src/styles/tokens.css` |
| **Forecasting Dashboard** | Upgraded in PR #124 (`e816621`) with KPI summary strip, Actual vs Forecast Trend chart, Monthly Breakdown bar chart, Backtest MAE bars, responsive layout, and zero console errors. | **Low** — Verified by 11/11 Playwright tests. | **Done** | `web/src/components/SourceRevenueForecast.tsx`, `SourceRevenueForecast.css` |
| **Monolithic `App.tsx` Maintainability** | `web/src/App.tsx` is 5,618 lines containing 8 pages (`dashboard`, `customers`, `campaigns`, `reviews`, `decisions`, `monitoring`, `governance`, `models`). | **Medium** — High cognitive load; must avoid risky big-bang rewrites while improving shared CSS/UX states safely. | **P2** | `web/src/App.tsx`, `web/src/styles/app.css` |
| **Campaign Self-Approval UX Feedback** | UI does not explicitly indicate why a campaign creator cannot approve their own campaign when `created_by === currentUser.id`. | **Medium** — Users see generic 403 error instead of clear governance guidance. | **P2** | `web/src/App.tsx`, `web/src/api.ts` |

### D. Testing & Quality Gates (Baseline Before Fixes)

- `ruff check .`: **PASS** (0 issues)
- `black --check .`: **PASS** (337 files unchanged)
- `mypy services api worker --ignore-missing-imports`: **PASS** (144 source files, 0 issues)
- Offline `pytest` (`DATABASE_URL=sqlite:///:memory:`): **2,408 passed, 29 skipped (PostgreSQL-only), 0 failed**
- `tests/security/test_serverless_pool_config.py`: **16/16 passed** (10/10 consecutive stress runs)
- Frontend build (`tsc -b && vite build`): **PASS** (1,594 modules, 3.82s)

### E. Infrastructure & Operations

- **Docker Compose**: Defines `db` (Postgres 15), `api`, `worker`, and `web` with healthchecks and required env vars (`POSTGRES_PASSWORD`, `JWT_SECRET`, `BOOTSTRAP_ADMIN_*`).
- **Persistent Worker Hosting**: Standalone worker (`python -m worker`) cannot run as a persistent daemon on Vercel Serverless; requires dedicated container/VM host (not yet deployed to production).
- **PostgreSQL Live Migrations & Least-Privilege Roles**: Verified in CI (`alembic upgrade head`, `scripts/db_permissions.sql`, `scripts/runtime_roles.sql`), not run against local host (no local PostgreSQL service running in this environment).

---

## 3. Root Cause Analysis: HTTP 500, Golden Customer & Monitoring Partial Loading

1. **HTTP 500 / 503 Handling & Correlation ID Loss (`api/diagnostics.py`, `api/database.py`)**:
   - `SafeExceptionMiddleware` sits outer to `AuditMiddleware`, so unhandled exceptions bypassed `AuditMiddleware`'s `X-Request-ID` / `X-Correlation-ID` response headers, and transient DB pool timeouts (`SQLAlchemyTimeoutError`) or disconnections (`OperationalError`, `DisconnectionError`) returned generic `500 Internal server error` without `Retry-After`.
   - `get_db()` relied on context exit without an explicit `session.rollback()` on handler exceptions.
   - **Fixed**: `SafeExceptionMiddleware` now maps `SQLAlchemyTimeoutError`/`OperationalError`/`DisconnectionError` to HTTP `503` with `Retry-After: 2`, preserves `X-Request-ID` and `X-Correlation-ID` headers on 500/503 responses, and `get_db()` explicitly calls `session.rollback()` on exception.
2. **Monitoring Endpoint Partial Failure & Health Conflation (`api/monitoring.py`)**:
   - `GET /monitoring/dashboard` ran 4 table queries (`ModelDriftMetric`, `CampaignMeasurement`, `AuditEvent`, `PipelineRun`) in a single non-isolated transaction; failure on any one table caused HTTP 500 for the whole endpoint, and empty results were indistinguishable from unavailable data.
   - **Fixed**: Isolated each sub-query in a nested savepoint (`db.begin_nested()`) with explicit `section_status` (`available` / `unavailable` / `restricted`) and `health_status` (`healthy` / `warning` / `unavailable` / `not_configured`).
3. **Frontend Partial Loading, Timeout & Retry Gaps (`web/src/api.ts`, `web/src/App.tsx`)**:
   - `request()` in `web/src/api.ts` lacked an `AbortController` timeout and passed raw 5xx text.
   - `refreshWorkspace()` in `web/src/App.tsx` swallowed HTTP `401`, displayed the partial-loading banner even when *all* endpoints failed, overwrote valid data with empty arrays on failure, and offered no per-section `"Coba lagi"` retry.
   - **Fixed**: Added 25s `AbortController` timeout (`408` classification), safe 5xx user messages, independent `WorkspaceSectionKey` state tracking, immediate `401` session expiration, dynamic partial vs full-failure banner, and per-section `retryWorkspaceSection(key)` buttons that reload only the failed section while preserving all valid data.
4. **Forecasting HTTP 408 & Chart Visibility (`api/source_revenue.py`, `web/src/api.ts`, `web/src/components/SourceRevenueForecast.tsx`, `SourceRevenueForecast.css`)**:
   - **Root Cause (HTTP 408)**: `web/src/api.ts` aborted `GET /forecasts/revenue` at 25s (e.g., during Neon Serverless cold start + concurrent dashboard load) and threw `ApiError(..., 408)`, while `SourceRevenueForecast.tsx` had no `408`/`503` handler (rendering `Gagal memuat proyeksi (HTTP 408).`), and `api/source_revenue.py` re-scanned all `source.transactions` rows and recomputed backtests on every dashboard load.
   - **Fixed**: Added provenance-keyed in-process cache in `api/source_revenue.py` keyed by `(source_batch_id, horizon_months, transactions_sha256, published_at)` verified live against `stg.ingestion_batches`, raised `sourceRevenueForecast` timeout to `45_000ms` in `web/src/api.ts`, added explicit `408`/`503` guidance in `SourceRevenueForecast.tsx`, and added explicit `width`/`height` + `aspect-ratio` + `min-height: 180px` on both SVG charts (verified non-zero bounding boxes across `1440px`, `1366px`, `768px`, `375px`).
5. **CI E2E Failure Remediation (Run `48542116853`)**:
   - `Quality, Security and Backend Tests` **PASSED** (PostgreSQL migrations, `0028→0027→0026→0027→0028` rollback, least-privilege roles, Schemathesis).
   - 4 failures in `Frontend RBAC End-to-End Tests` (`71 passed, 4 failed`) fixed: (a) `web/src/api.ts` now preserves explicit safe `body.detail` on 5xx instead of overriding test/server messages, and (b) `api/campaigns.py` accepts all `*_sim` simulator channels (`pattern=r"^[a-z][a-z0-9_]*_sim$"`, including `whatsapp_sim` used by Campaign Builder) while still rejecting non-simulator channels (`"email"` -> `422`).
