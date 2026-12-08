# VTEKI Customer Intelligence

Platform Customer Intelligence berbasis PostgreSQL, FastAPI (JWT/RBAC + immutable audit trace), batch worker orchestration, dan React/Vite.

> **Status jujur:** Infrastruktur backend/API, governance, model review/approval, NBA fail-closed engine, campaign simulator, forecasting projector, dan monitoring telah diverifikasi pada environment lokal/terisolasi. Aktivasi produksi penuh masih memerlukan feed data pelanggan resmi, model produksi yang lulus review independen & usage approval, worker persisten produksi, serta UAT bisnis formal oleh penguji independen.

## 1. Prasyarat & Setup Environment

1. Salin `.env.example` menjadi `.env`:
   - PowerShell: `Copy-Item .env.example .env`
   - macOS/Linux: `cp .env.example .env`
2. Ganti seluruh nilai rahasia di `.env` (`POSTGRES_PASSWORD`, `BOOTSTRAP_ADMIN_PASSWORD`, `JWT_SECRET`, serta variabel password akun demo bila menggunakan lingkungan demo/staging) dengan nilai kuat dan unik. Gunakan karakter alfanumerik untuk password PostgreSQL karena Docker Compose menyusunnya ke URL koneksi. **Jangan pernah commit `.env`.**

### Variabel Environment Utama

| Variabel | Wajib | Deskripsi |
| --- | --- | --- |
| `DATABASE_URL` | Ya | Koneksi SQLAlchemy (PostgreSQL untuk runtime/staging/prod, `sqlite://` untuk unit test lokal). |
| `MIGRATION_DATABASE_URL` | Opsional | Koneksi migrator Alembic (default memakai `DATABASE_URL`). |
| `JWT_SECRET` | Ya | Secret HS256 untuk penandatanganan token JWT. |
| `APP_ENV` / `VERCEL_ENV` | Opsional | Set `production` di produksi untuk mengunci gerbang demo sintetis secara fail-closed. |
| `VTEKI_DEMO_SYNTHETIC_FEED` | Opsional | `true` hanya pada lingkungan non-produksi untuk membuka gerbang feed demo sintetis berlabel. |
| `CORS_ALLOW_ORIGINS` | Opsional | Daftar origin CORS dipisahkan koma. |
| `PIPELINE_INTERVAL_MINUTES` | Opsional | Interval scheduler audit pipeline worker (default `15`). |
| `PREDICTION_IMPORT_ROOT` | Opsional | Direktori root artefak prediksi untuk job worker `prediction_import`. |
| `DEMO_ADMIN_PASSWORD`, `DEMO_ANALYST_PASSWORD`, `DEMO_OPERATOR_PASSWORD`, `DEMO_CAMPAIGN_MANAGER_PASSWORD` | Demo | Password akun demo 4 peran untuk `python -m api.demo_accounts` (jangan gunakan password lemah). |

## 2. Menjalankan Stack Lokal

### Menggunakan Docker Compose (PostgreSQL + API + Worker + Web)

```powershell
docker compose --env-file .env up --build -d
docker compose exec api python -m api.bootstrap
```

- Web App: `http://localhost` (atau `http://localhost:5173` saat menjalankan Vite dev server di `web/`)
- OpenAPI Docs: `http://localhost:8000/docs`
- Health Check: `GET http://localhost:8000/health`

### Menjalankan Tanpa Docker (Pengembangan Lokal)

```powershell
python -m venv .venv
.\.venv\Scripts\pip install -r requirements.txt -r requirements-dev.txt
```

Jalankan migrasi Alembic terhadap database PostgreSQL lokal/staging:

```powershell
alembic upgrade head
alembic heads   # harus menampilkan 1 head: 0028_expand_customer_code
```

## 3. Arsitektur Database & Keamanan (Least-Privilege)

Skema database terbagi menjadi domain terpisah:

- `core`: user, role, customer terdaftar, identity review.
- `source`: tabel sumber CRM/transaksi/katalog/consent/membership/service_cases/branches.
- `identity`: `golden_customers`, `source_identity_mapping`, `registry_versions`, `review_audit_log`.
- `customer360`: `profile_snapshots` (snapshot versi point-in-time).
- `segmentation`: `rfm_lifecycle_snapshots` (segmentasi rule-based RFM & lifecycle).
- `stg`: ingestion batch dan pipeline run.
- `feat`: customer features.
- `ml`: `model_drift_metrics`, `prediction_review_runs`, `prediction_review_records`.
- `dec`: `nba_decisions` dan `human_overrides`.
- `act`: `campaigns`, `campaign_contact_history`, `batch_jobs`.
- `msr`: `campaign_measurements` (observed vs incremental, atau `AWAITING_OUTCOMES`).
- `gov`: `audit_event` (immutable via trigger PostgreSQL) dan `decision_traces`.

### Role Runtime & Pemisahan Hak Akses

- Jalankan `scripts/db_permissions.sql` dan `scripts/runtime_roles.sql` untuk memisahkan role `vteki_api_runtime` dan `vteki_worker_runtime` dari role migrator/admin.
- Akses `source.crm_customers` dibatasi pada **column-level `SELECT`** (`crm_customer_id`, `full_name`, `source_batch_id`, `join_date`, `preferred_branch_code`); kolom PII (`phone_raw`, `email_raw`, `birth_month`, `gender`, `member_code`) **tidak pernah** diberikan ke API maupun worker runtime.
- `AuditMiddleware` menyematkan `X-Request-ID` dan `X-Correlation-ID` pada setiap respons; seluruh aksi bisnis utama dicatat di `gov.audit_event`.

## 4. Endpoint API Utama

- **Auth & RBAC:** `POST /auth/login`, `GET /auth/me`, `POST /auth/users`
- **Customer 360 & Golden Customer:** `GET /customers`, `POST /customers`, `GET /customers/{id}/provenance`, `PUT /customers/{id}/golden-identity`, `GET /customers/golden`, `GET /customers/golden/page`, `GET /customers/golden/summary`, `GET /customers/golden/export` (CSV konsisten dengan DB & filter), `GET /customers/golden/{golden_id}`, `GET /customers/golden/{golden_id}/provenance`
- **Identity Review:** `GET /identity-reviews`, `POST /identity-reviews`, `POST /identity-reviews/{id}/decision`, `GET /governance/identity-reviews`, `POST /governance/identity-reviews/{id}/resolve`
- **Model Review & Usage Approval:** `GET /model-predictions/runs`, `POST /model-predictions/runs/import`, `POST /model-predictions/runs/{id}/review` (Separation of Duties: reviewer != submitter), `POST /model-predictions/runs/{id}/usage` (khusus `admin`), `GET /model-predictions/runs/{id}/records`
- **NBA & Governance:** `GET /decisions/next-best-actions`, `POST /decisions/next-best-actions/evaluate`, `GET /decisions/summary`, `POST /governance/nba-decisions/{id}/override`, `GET /governance/reconstruct/{correlation_id}`
- **Campaign & Simulator:** `GET /campaigns`, `POST /campaigns`, `POST /campaigns/{id}/request-approval`, `POST /campaigns/{id}/approve`, `POST /campaigns/{id}/launch` (selalu channel simulator, tanpa pengiriman eksternal)
- **Revenue Forecasting:** `GET /forecasts` (terhubung ke `services.decision.forecasting.projector`, mengembalikan `AWAITING_OUTCOMES` / `INSUFFICIENT_BASELINE_DATA` secara jujur bila data belum lengkap, atau `COMPUTED_SCENARIOS` berlabel `ASSUMPTION_ONLY`)
- **Monitoring & Audit:** `GET /monitoring/dashboard`, `GET /monitoring/metrics`, `POST /monitoring/drift`, `POST /monitoring/measurements`, `GET /audit/events`, `GET /audit/trace/{correlation_id}`

## 5. Pengujian & Quality Gates

```powershell
$env:DATABASE_URL="sqlite://"
$env:JWT_SECRET="local-test-secret-not-for-production"

ruff check .
black --check .
mypy services api worker --ignore-missing-imports
pytest -v tests
```

Untuk verifikasi dry-run 14 skenario UAT (sandbox SQLite lokal):

```powershell
$env:PYTHONPATH="."
$env:DATABASE_URL="sqlite://"
$env:JWT_SECRET="local-test-secret-not-for-production"
python docs/christ_business/demo/uat_dry_run.py --no-write
```

Untuk memastikan build frontend bebas regresi (tanpa mengubah UI):

```powershell
cd web
npm ci
npm run build
```

## 6. Demo Flow & Akun 4 Peran

Lihat panduan lengkap di:

- [PANDUAN_DEMO_4_PERAN.md](docs/christ_business/reference/PANDUAN_DEMO_4_PERAN.md) — penyiapan akun `admin`, `analyst`, `operator`, dan `campaign_manager` via `python -m api.demo_accounts` (tanpa password hardcoded di repo) dan alur demo per peran.
- [BUSINESS_UAT_CHECKLIST.md](docs/BUSINESS_UAT_CHECKLIST.md) — checklist UAT bisnis formal untuk penguji independen.
- [FINAL_COMPLETION_REPORT_2026-12-08.md](docs/FINAL_COMPLETION_REPORT_2026-12-08.md) — laporan final menyeluruh status 16 modul, bukti pengujian, dan blocker.

Alur end-to-end yang terverifikasi pada backend/API (`tests/test_e2e_demo_flow.py`):

`Customer 360` -> `Identity Match/Review` -> `Model Import & Independent Review (SoD)` -> `Usage Approval (Admin)` -> `NBA Evaluation` -> `Campaign Approval & Simulator (Worker)` -> `Measurement` -> `Revenue Forecasting & Monitoring` -> `Audit Reconstruction`

## 7. Model Review & Batasan Serving

- Artefak yang diimpor ke `/model-predictions/runs/import` harus berstatus `development_only: true`, `serving_ready: false`, `approved: false`.
- Review teknis harus dilakukan oleh pengguna berbeda dari pengunggah (`409 Conflict` bila mencoba self-review).
- Review teknis **tidak** otomatis mengaktifkan serving; diperlukan keputusan eksplisit `usage_approved = true` oleh `admin` dengan penetapan `model_author` yang terpisah dari `reviewed_by`.
- Tanpa skor yang lulus gerbang penuh (review independen + usage approval + kontrak lengkap + belum kedaluwarsa 30 hari), NBA bersikap **fail-closed** (`NO_ACTION`, `expected_value: null`).

## 8. Hosting & Deployment

Lihat panduan deployment lengkap di [DEPLOYMENT_VERCEL_RENDER_NEON.md](docs/DEPLOYMENT_VERCEL_RENDER_NEON.md).

Ringkasan arsitektur target:
- **Database:** PostgreSQL terkelola (Neon) dengan migrasi Alembic `alembic upgrade head` dan role runtime least-privilege (`scripts/runtime_roles.sql`).
- **API & Web:** Vercel / Render (perhatikan bahwa Vercel Serverless tidak memiliki persistent worker daemon maupun volume permanen; untuk worker `campaign_execution` dan `prediction_import` diperlukan host worker persisten seperti Render Background Worker / container).

## 9. Troubleshooting Singkat

- **`RuntimeError: DATABASE_URL is required`**: pastikan `DATABASE_URL` dan `JWT_SECRET` sudah diekspor pada shell atau tersedia di `.env`.
- **`ModuleNotFoundError: No module named 'worker'` saat menjalankan skrip di `docs/`**: jalankan dari root repo dengan `$env:PYTHONPATH="."` (PowerShell) atau `PYTHONPATH=.` (bash).
- **NBA mengembalikan `NO_ACTION` / `serving_ready: false`**: periksa `score_state`, `score_unavailable_reason`, dan `unavailable_sources` pada respons API; ini adalah perilaku fail-closed yang disengaja bila pemetaan Golden belum `APPROVED`, skor belum lulus review + usage approval, atau sumber consent/eligibility/catalogue belum terhubung.
- **Forecasting mengembalikan `AWAITING_OUTCOMES` atau `INSUFFICIENT_BASELINE_DATA`**: proyeksi hanya dihitung bila terdapat pengukuran kampanye `COMPUTED`, jumlah pelanggan treatment tercatat, dan riwayat pendapatan bulanan aktual tersedia di `source.transactions`.
