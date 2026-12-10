# VTEKI Customer Intelligence — Security Architecture & Controls

## 1. Authentication & Session Security
- **Password Hashing**: `bcrypt` (12 rounds with SHA-256 pre-hash in `api/security.py`). Minimum bootstrap/demo password length: 12 characters.
- **Tokens**: JWT HS256 (`ACCESS_TOKEN_TTL=30m` default). Fails closed if `JWT_SECRET` is unset.
- **Login Rate Limiting**: Sliding-window temporary lockout (`5` failed attempts / `60s` window → `60s` temporary lockout per IP+email pair, `api/auth.py`).

## 2. Role-Based Access Control (RBAC) & Separation of Duties
- Enforced server-side on every endpoint via `require_roles(...)` (`admin`, `analyst`, `operator`, `campaign_manager`) and mirrored in UI.
- **Model Usage Fail-Closed**: Predictions require explicit `usage_approved=True` by an `admin`; `model_author` cannot self-approve; non-admins receive HTTP 403.
- **Campaign Dual Control (FRD §4)**: Campaign creator (`created_by == actor.id`) is rejected with HTTP 403 on both `POST /campaigns/{id}/approve` and `POST /governance/campaigns/{id}/approval`.
- **Simulator-Only Channel Guard (NFR-10)**: `CampaignCreate.channel` enforces `^[a-z][a-z0-9_]*_sim$`; non-simulator channels (e.g., `"email"`) are rejected with HTTP 422.

## 3. HTTP Security & Safe Diagnostics
- **Security Headers (`SecurityHeadersMiddleware`)**: `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: strict-origin-when-cross-origin`, `Permissions-Policy: camera=(), microphone=(), geolocation=()`.
- **Safe Error Responses (`SafeExceptionMiddleware`)**: Never leaks stack traces, SQL queries, or tokens; attaches `X-Request-ID` & `X-Correlation-ID` on 500/503 responses.
- **Least-Privilege Database Roles**: `scripts/db_permissions.sql` and `scripts/runtime_roles.sql` separate `vteki_migrator`, `vteki_api_runtime`, `vteki_worker_runtime`, and `vteki_identity_reviewer` (verified in GitHub Actions CI).
- **Secrets Hygiene**: `.env`, `crm_customers.csv`, and private credentials are excluded from Git and verified by `tests/security/test_allowlist.py`.
