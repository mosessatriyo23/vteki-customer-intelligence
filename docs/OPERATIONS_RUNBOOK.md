# VTEKI Customer Intelligence — Operations Runbook

## 1. Incident Triage via Correlation ID
Every frontend request generates `X-Correlation-ID` (`web/src/api.ts`) and every API response — including HTTP 500 and HTTP 503 via `SafeExceptionMiddleware` — returns `X-Request-ID` and `X-Correlation-ID`.
1. Obtain the `correlation_id` from browser DevTools Network tab or the Audit Trail (`Pemantauan & Riwayat Aktivitas`).
2. Search backend logs for `correlation_id=<id>` to inspect `stage` and `exception_type` (sensitive payloads/secrets are stripped by `log_safe_exception`).
3. Use `GET /governance/reconstruct/{correlation_id}` (Admin/Analyst) to reconstruct business workflow steps.

## 2. Common Failure Playbooks
| Symptom | Likely Cause | Immediate Action |
|---|---|---|
| **HTTP 503 (`Retry-After: 2`)** | Neon cold start or transient `DB_POOL_SIZE=1` contention | Frontend automatically retries idempotent `GET` once; user can click per-section `Coba Lagi <Section>`. Check Neon compute status if persistent. |
| **HTTP 408 / 504 Timeout** | Serverless function timeout (Vercel 10s Hobby limit) or slow Neon wake-up | Verify `api/source_revenue.py` provenance cache hit; evaluate upgrading Vercel Fluid Compute or hosting API on persistent container. |
| **HTTP 403 on Campaign Approval** | Creator attempting to self-approve (FRD §4) or non-authorized role | Expected governance control. Have a different `admin` or `campaign_manager` approve. |
| **HTTP 403 on Model Usage** | Non-Admin attempting to grant/revoke `usage_approved` | Expected governance control. Escalate to `admin` after independent human review. |
| **Monitoring shows `unavailable`** | One or more monitoring tables returned `SQLAlchemyError` | Inspect `section_status` in `GET /monitoring/dashboard` to pinpoint the failing table/grant (`scripts/runtime_roles.sql`). |
