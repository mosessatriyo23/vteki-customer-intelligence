# V-TEKI Capstone UAT — 14 Skenario Independen & Evidence Production

- **Target Production:** `https://vteki-customer-intelligence.vercel.app`
- **Database Production:** Neon `vteki-production` (`shiny-wildflower-25862699`, branch `production`, DB `vteki`, Alembic `0027_prediction_usage_authorization`)
- **Executed (UTC):** `2026-12-02T12:49:23.576622+00:00`
- **Ringkasan Status UAT:** **13/13 PASS** (`UAT-01`–`UAT-13`), **1 PARTIAL_BLOCKED** (`UAT-14`) — **bukan 14/14 PASS**.
- **Blocker Aktif (`BLOCKED`):**
  1. **Worker Persisten Production (`PREDICTION_IMPORT_ROOT`):** `BLOCKED` pada Vercel Serverless (tidak ada persistent volume/storage maupun background worker daemon; `/tmp` ephemeral dan `/var/task` read-only).
  2. **Model Serving Asli Moses (`services/data/models/prediction_contract.py`):** `BLOCKED` untuk production serving (masih memproduksi kontrak dev-only `SCHEMA_PARTIAL` / `INVALID_SCORE` tanpa CLV & `prediction_id`, sehingga governance memblokir penggunaannya di NBA).

## Ringkasan 14 Skenario UAT

| ID | Skenario | Expected | Actual / Bukti | Status |
| --- | --- | --- | --- | --- |
| **UAT-01** | Production Health & Database Readiness (0027 Applied) | HTTP 200 {'status':'ok','database':'ok'} and migration 0027 active. | `{"http_status": 200, "body": {"status": "ok", "database": "ok"}, "alembic_version": ["0027_prediction_usage_authorization"]}` (corr: `uat-01-5f560add`) | **PASS** |
| **UAT-02** | Authentication Rejects Invalid Password Without Secret Leak | HTTP 401 with {'detail': 'Invalid email or password'}. | `{"http_status": 401, "body": {"detail": "Invalid email or password"}}` (corr: `uat-02-52e8495f`) | **PASS** |
| **UAT-03** | Three Separate Accounts Login & Role Verification (Moses, James Marvin, Christ) | HTTP 200 for all; Moses=['analyst'], James Marvin=['analyst'], Christ=['admin']; 3 distinct user IDs. | `{"moses": {"login_status": 200, "me_status": 200, "me": {"id": 1, "email": "moses.author.demo@example.com", "roles": ["analyst"]}}, "jame...` (corr: `uat-03`) | **PASS** |
| **UAT-04** | RBAC Permission Denied for Non-Admin on Admin Health Endpoint | Moses=403, James Marvin=403, Christ=200. | `{"moses": 403, "james_marvin": 403, "christ": 200}` (corr: `uat-04`) | **PASS** |
| **UAT-05** | Synthetic Customers SINTETIS-A, SINTETIS-B, SINTETIS-C & Approved Golden IDs | SINTETIS-A, SINTETIS-B, SINTETIS-C present with matching APPROVED Golden IDs. | `{"http_status": 200, "matched_codes": ["SINTETIS-A", "SINTETIS-B", "SINTETIS-C"]}` (corr: `uat-05-verified`) | **PASS** |
| **UAT-06** | Invalid Input Rejection on Non-Development / Malformed Prediction Import | HTTP 400 Bad Request. | `{"http_status": 400, "body": {"detail": "Only development-only artifacts can enter this review queue"}}` (corr: `uat-06-2e7e99cf`) | **PASS** |
| **UAT-07** | Missing Prediction Run Returns HTTP 404 | HTTP 404 Not Found. | `{"http_status": 404, "body": {"detail": "Prediction review run not found"}}` (corr: `uat-07-b00c2b08`) | **PASS** |
| **UAT-08** | D1 Separation of Duties — Author Self-Review Denied (409) | HTTP 409 Conflict. | `{"http_status": 409, "body": {"detail": "A different reviewer must inspect this run"}, "run_id": 2}` (corr: `uat-08-e088999d`) | **PASS** |
| **UAT-09** | Premature Usage Approval Denied Before Independent Review (409) | HTTP 409 Conflict. | `{"http_status": 409, "body": {"detail": "Approval requires completed independent review by a non-author"}, "run_id": 2}` (corr: `uat-09-792a0a61`) | **PASS** |
| **UAT-10** | RBAC Usage Authorization Denied for Analyst Role (403) | HTTP 403 Forbidden. | `{"http_status": 403, "body": {"detail": "Insufficient role"}, "run_id": 2}` (corr: `uat-10-313fe3a0`) | **PASS** |
| **UAT-11** | Independent Review by James Marvin ('sintetis, evaluasi demo') Does Not Auto-Grant Usage | HTTP 200, review_status='reviewed', reviewed_by=James Marvin ID, review_note='sintetis, evaluasi demo', usage_approved=null, NBA score_state='SCORE_PRESENT_NOT_APPROVED'. | `{"http_status": 200, "run_id": 2, "review_status": "reviewed", "reviewed_by": 4, "review_note": "sintetis, evaluasi demo", "usage_approve...` (corr: `capstone-uat-6e814c0e13e94e83`) | **PASS** |
| **UAT-12** | Decider Admin (Christ) Grant & Revoke + NBA Score Gate (SINTETIS-A/B/C) | After grant: A=SCORE_READY, B=SCORE_PRESENT_NOT_APPROVED, C=SCORE_MISSING. After revoke: A/B=SCORE_PRESENT_NOT_APPROVED, C=SCORE_MISSING. | `{"run_id": 2, "grant_status": 200, "grant_usage_approved": true, "nba_after_grant": {"A": {"http_status": 201, "score_state": "SCORE_READ...` (corr: `capstone-uat-6e814c0e13e94e83`) | **PASS** |
| **UAT-13** | End-to-End Audit Trail Reconstruction & Correlation Trace | HTTP 200 with all 5 required event types and missing=[]. | `{"http_status": 200, "reconstructed_in_seconds": 0.4388, "audit_event_types": ["http.request", "model.prediction_run.imported_for_review"...` (corr: `capstone-uat-6e814c0e13e94e83`) | **PASS** |
| **UAT-14** | Worker prediction_import Volume Processing & Real Moses Model Run Check | Local persistent Worker processes artifact cleanly; Production Worker & real serving Moses model status reported honestly. | `{"local_worker_import": {"local_worker_processed": true, "batch_job_id": 1, "correlation_id": "worker-import-proof-1db0e80c29d0", "worker...` (corr: `worker-import-proof-1db0e80c29d0`) | **PARTIAL_BLOCKED** |

## File Evidence Terlampir (Tanpa Secret/Credential)
- `01_deployment_and_worker_import.json`
- `02_accounts_and_rbac.json`
- `03_synthetic_customers_abc.json`
- `04_synthetic_flow_and_james_review.json`
- `05_uat_14_independent_results.json`
- `06_production_smoke_tests.json`
