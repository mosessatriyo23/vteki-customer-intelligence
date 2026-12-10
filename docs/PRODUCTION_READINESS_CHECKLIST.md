# VTEKI Customer Intelligence — Production Readiness Checklist

- **Date**: 2026-12-10
- **Branch**: `marvin/forecasting-dashboard-ui-vteki-brand`
- **Base `origin/main` SHA**: `c9177ba`

---

## 1. Security, RBAC & Access Control

| Check | Status | Evidence / Notes |
| --- | --- | --- |
| Password hashing | **PASS** | bcrypt (12 rounds, SHA-256 pre-hash) in `api/security.py`. |
| JWT & Session TTL | **PASS** | HS256, `ACCESS_TOKEN_TTL=30m`, fail-closed if `JWT_SECRET` unset. |
| Login rate limiting | **PASS** | 5 attempts / 60s window / 60s temporary lockout (`api/config.py`, `api/auth.py`). |
| Role-based access control (4 roles: `admin`, `analyst`, `operator`, `campaign_manager`) | **PASS** | Enforced on FastAPI endpoints via `require_roles(...)` AND mirrored in UI; verified by `tests/security/test_auth.py` and `web/e2e/rbac.spec.ts`. |
| Campaign approval separation of duties (FRD §4) | **PASS** | `api/campaigns.py` & `api/governance.py` reject creator self-approval (`403`); UI disables self-approve button. |
| Simulator-only channel enforcement (NFR-10) | **PASS** | `CampaignCreate.channel` restricted to `Literal["email_sim", "sms_sim", "push_sim"]` (`422` for non-simulator channels). |
| Security allowlist & secret hygiene | **PASS** | `tests/security/test_allowlist.py` verified; `.env`, `crm_customers.csv`, and credentials excluded from Git. |
| CORS configuration | **PASS (Env-driven)** | `CORS_ALLOW_ORIGINS` env var; disabled by default when unset (`api/main.py`). |
| Input validation & safe error responses | **PASS** | Pydantic strict schemas + `SafeExceptionMiddleware` stripping stack traces/secrets. |

---

## 2. Database, Connection Pooling & Reliability

| Check | Status | Evidence / Notes |
| --- | --- | --- |
| Bounded serverless connection pool | **PASS** | `DB_POOL_SIZE=1`, `DB_MAX_OVERFLOW=0`, `pool_pre_ping=True`, `pool_recycle=60`, `pool_timeout=15` (`api/database.py`). |
| Append-only audit persistence under burst load | **PASS** | `AuditMiddleware` runs off event loop (`run_in_threadpool`), shielded from cancellation, with bounded retry on transient `SQLAlchemyTimeoutError`/SQLite lock (`tests/security/test_serverless_pool_config.py`, 17/17 pass). |
| Least-privilege PostgreSQL runtime roles | **PASS (CI)** | `scripts/db_permissions.sql` and `scripts/runtime_roles.sql` verified in GitHub Actions CI (`quality-security-contract`). |
| Alembic single head & migration rollback | **PASS (CI)** | Verified in CI; local PostgreSQL not running in this Windows workspace. |
| Automated Production backup & restore drill | **BLOCKED (Infra)** | Managed Neon snapshots/PITR require owner-controlled Neon console policy & restore drill documentation. |

---

## 3. Infrastructure, Operations & Organizational Blockers

| Item | Status | Required Action (Owner / Infra) |
| --- | --- | --- |
| **Persistent Worker Hosting** (`python -m worker`) | **BLOCKED (Infra)** | Vercel Serverless cannot host a persistent daemon; deploy `Dockerfile.worker` to a dedicated container/VM host (e.g., Railway, Render, Fly.io, or Cloud Run) with healthchecks and least-privilege `vteki_worker_runtime` credentials. |
| **Independent Human Model Review & Sign-Off** | **BLOCKED (Governance)** | Run #1 was reviewed/approved by an agent per owner instruction; independent human reviewer (non-author) + business approver required before production serving. |
| **Independent Business UAT** | **BLOCKED (Human)** | Requires non-developer business tester execution using `docs/DEMO_AND_UAT_MASTER_GUIDE.md` & `docs/BUSINESS_UAT_CHECKLIST.md`. |
| **Open Business Decisions** | **BLOCKED (Business)** | Finalize churn window (90 vs 180 days), `WIN_BACK` definition, NBA EV parameters, and CLV tier conflict. |
| **Load / Stress Testing on Live Staging** | **NOT VERIFIED** | Local offline burst tests pass (17/17); production-scale load testing against Neon + dedicated worker host remains pending. |

---

## 4. Role Permission Matrix Summary

| Capability | Admin | Analyst | Operator | Campaign Manager |
| --- | :---: | :---: | :---: | :---: |
| User & Role Management (`/auth/users`) | Full | — | — | — |
| Audit Trail & Decision Reconstruction | Full | Read/Reconstruct | — | — |
| Model Review & Usage Approval | Review + Approve/Revoke | Review (No Usage Grant) | — | — |
| Customer 360 & Golden Snapshots | Read | Read | Read (No ML Scores) | Read (No ML Scores) |
| Revenue Forecasting (`/forecasts/revenue`) | Read | Read | Blocked (403, 0 API calls) | Read |
| Identity Reviews | Read + Resolve | — | Read + Resolve | — |
| Campaign Create / Submit / Launch | Full | Read | Read | Full |
| Campaign Approve (Dual Control) | Peer Only (No Self-Approve) | Blocked (403) | Blocked (403) | Peer Only (No Self-Approve) |
| Monitoring & Drift | Full | Read/Record | — | Read Measurements |
