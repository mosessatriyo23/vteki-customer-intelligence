# Laporan Final & Handoff Revisi Evaluator — VTEKI Customer Intelligence

**Tanggal Laporan:** 8 Desember 2026  
**Repository:** `mosessatriyo23/vteki-customer-intelligence`  
**SHA Dasar (`origin/main`):** `01e80bac47770070ad9527156d519500d496becf`  
**Branch Kerja & Push Target:** `marvin/revision-integration`  
**Status Keseluruhan:** Implementasi teknis & validasi developer telah diverifikasi pada branch revisi; **bukan 100% production-complete** karena masih terdapat item `BLOCKED` / `NOT VERIFIED` yang memerlukan data produksi, persetujuan manusia, worker persisten produksi, dan UAT independen manusia.

---

## 1. Ringkasan Project & Revisi

**VTEKI Customer Intelligence** adalah platform Customer Intelligence end-to-end berbasis PostgreSQL (12 skema domain), FastAPI (JWT/RBAC + immutable audit trail), worker batch orchestration, layanan Data/AI & Decisioning (`services/`), serta antarmuka React/Vite (`web/`).

Revisi ini menindaklanjuti seluruh temuan evaluator dengan pendekatan minimal, aman, dapat diuji, dan tetap mempertahankan arsitektur, desain, warna, font, serta pola UI VTEKI yang sudah ada.

---

## 2. Temuan Evaluator & Tindakan Perbaikan

| No | Temuan Evaluator | Tindakan Perbaikan yang Dilakukan | Status |
| --- | --- | --- | --- |
| 1 | Belum ada model yang lolos review pihak lain & izin penggunaan sehingga NBA/CLV/campaign menampilkan "Kosong" | Memverifikasi dan memulihkan alur penuh `Model Development → Model Review (SoD 409) → Admin Usage Approval (403/200) → Business Output`, memperbaiki regresi least-privilege CRM projection (`api/decision_inputs.py`, `scripts/runtime_roles.sql`) serta regresi `tests/test_prediction_usage_lifecycle.py`, dan menambahkan E2E smoke test (`tests/decision/test_e2e_demo_flow_smoke.py`). Tidak mengubah aturan governance atau menyetujui model produksi secara otomatis. | **Diimplementasikan & Diuji Developer** (Persetujuan model produksi: **Menunggu Manusia**) |
| 2 | Customer 360 perlu label "Data Contoh", sumber data, status identitas, dan audit file `crm_customers(5).csv` | Mengaudit workspace: `crm_customers(5).csv` **tidak tersedia** di repo (hanya `fixtures/intg_v1/crm_customers.csv`). Menambahkan badge **Data Contoh** di `web/src/GoldenSnapshotsPanel.tsx` saat mode simulasi aktif, menampilkan sumber `customer360.profile_snapshots`, status identitas, cutoff, serta menambahkan `GET /customers/golden/export` (CSV konsisten dengan DB & filter). Tidak membuat customer fiktif dan tidak mengubah Production. | **Diimplementasikan & Diuji Developer** (`crm_customers(5).csv`: **Blocked / Tidak Tersedia di Workspace**) |
| 3 | Revenue Forecasting sudah ada sebagai projector tetapi belum tersambung ke API & UI | Menyambungkan `GET /forecasts` (`api/forecasts.py`) ke `services/decision/forecasting/projector.py` (`project_revenue`) menggunakan `msr.campaign_measurements` (`COMPUTED`), `act.campaign_contact_history`, dan `source.transactions`. Mengekstrak `web/src/RevenueForecastPanel.tsx` dan memperbarui `web/src/api.ts` + `web/src/App.tsx` untuk menampilkan grafik baseline vs skenario (`Konservatif`, `Basis`, `Optimistis`), asumsi, sumber data, dan empty state jujur (`AWAITING_OUTCOMES` / `INSUFFICIENT_BASELINE_DATA`). | **Diimplementasikan & Diuji Developer** |
| 4 | Penguji berhenti pada layar kosong di "Tinjau Hasil Model" | Memperjelas empty state pada halaman **Tinjau Hasil Model** (`web/src/App.tsx`) dan **Proyeksi Pendapatan** (`web/src/RevenueForecastPanel.tsx`) dengan penjelasan penyebab serta langkah berikutnya yang konkret. | **Diimplementasikan & Diuji Developer** |
| 5 | Personalized Nudge memakai template, bukan LLM | Mengaudit dokumen brief & governance (`REASON_CODE_EVIDENCE_DESIGN_2026-11-17.md`, `FINAL_HANDOFF_CHRIST.md`): brief tidak mewajibkan LLM; template terverifikasi dengan fact-package whitelist justru ditetapkan demi keamanan PII dan bebas halusinasi. Template dipertahankan dan teruji. | **Terverifikasi Sesuai Brief** |
| 6 | Definisi bisnis terbuka (churn 90/180 hari, `WIN_BACK`, parameter EV) | Mengaudit seluruh dokumen repo: churn horizon **90 hari** dan `WIN_BACK` = **Bab 1 `DORMANT` (181–365 hari)** sudah diputuskan mentor (29–30 Nov & 3 Des 2026), sedangkan parameter EV (`REVENUE_FACTOR_BY_ACTION`, `INCENTIVE_COST_RULES`) & `ADJACENT_CATEGORIES` tetap dicatat tegas sebagai **OPEN BUSINESS DECISION (`PROVISIONAL`)**. | **Terdokumentasi Jujur** |
| 7 | UAT 2 Desember hanya menguji API; butuh Business UAT oleh tester independen | Menyusun 10 skenario Business UAT berurutan (UI + alur bisnis end-to-end) di `docs/DEMO_AND_UAT_MASTER_GUIDE.md` dan checklist detail di `docs/BUSINESS_UAT_CHECKLIST.md`, ditandai **`NOT VERIFIED`** sampai dijalankan penguji independen manusia. | **Dokumen Siap / `NOT VERIFIED` oleh Tester Independen** |
| 8 | Permintaan 4 akun demo resmi (Admin, Analyst, Operator, Campaign Manager) | Mengaudit `api/demo_accounts.py` dan memverifikasi login + RBAC + SoD 4 akun demo resmi via `tests/security/test_demo_accounts.py` (PASS), mengklarifikasi `e2e-*@example.com` bukan akun demo aktif, dan mendokumentasikan cara aman memperoleh password tanpa secret di repo. | **Diimplementasikan & Diuji Developer** |
| 9 | `App.tsx` ~5.000 baris & panduan demo tersebar di ~115 dokumen | Melakukan ekstraksi bertahap yang aman (`web/src/RevenueForecastPanel.tsx`, mengurangi duplikasi di `App.tsx` tanpa risiko regresi) dan membuat 1 dokumen utama resmi `docs/DEMO_AND_UAT_MASTER_GUIDE.md` tanpa menghapus 115 dokumen historis. | **Diimplementasikan & Diuji Developer** |

---

## 3. Status Seluruh 16 Modul

Legend status: `COMPLETE` | `PARTIAL` | `BLOCKED` | `NOT VERIFIED`

| No | Modul | Status | UI | API & Service | DB / Source | RBAC & Empty State | Bukti Test & Catatan |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | **Customer Data Integration** | `PARTIAL` | Tersedia (status & snapshot) | `pg_loader.py`, `contracts.py`, Alembic `0028` | `source.*`, `stg.*` | RBAC aktif; tanpa data prod | Unit/integration test PASS; feed produksi resmi belum tersedia (`BLOCKED` untuk prod). |
| 2 | **Identity Resolution** | `COMPLETE` (Teknis) | Antrean & keputusan review | `/identity-reviews`, `/governance/identity-reviews`, `resolver.py` | `identity.*`, `core.identity_reviews` | `operator`/`analyst`/`admin`; no auto-merge | Teruji di E2E & unit tests; tautan Golden wajib `APPROVED`. |
| 3 | **Customer 360** | `COMPLETE` (Demo/Teknis) | `GoldenSnapshotsPanel.tsx` + badge **Data Contoh** | `/customers/golden`, `/page`, `/summary`, `/export` (CSV), `/provenance` | `customer360.profile_snapshots` | 4 role baca; CLV/churn `null` bila belum approved | `test_golden_export.py`, `test_golden_page.py`, `test_golden_summary.py` PASS. |
| 4 | **Feature Management** | `COMPLETE` (Dev/Snapshot) | Provenance fitur | `services/data/features/` (point-in-time) | `feat.customer_features` | RBAC baca | Teruji anti-leakage di `tests/data/`. |
| 5 | **Customer Segmentation** | `COMPLETE` | RFM & Lifecycle pada Golden 360 | `services/data/segmentation/` (rule-based) | `segmentation.rfm_lifecycle_snapshots` | 4 role baca | Rule-based terjelaskan; tidak diklaim sebagai output ML. |
| 6 | **Churn Prediction** | `BLOCKED` (Prod) / `PARTIAL` (Dev) | Tinjau Hasil Model & ringkasan | `services/data/models/churn_*`, score gate | `ml.prediction_review_*` | Score gate blokir skor unapproved | Pipeline dev teruji; model asli Moses masih `SCHEMA_PARTIAL` (dev-only) & butuh human approval. |
| 7 | **Customer Lifetime Value (CLV)** | `BLOCKED` (Prod) / `PARTIAL` (Dev) | Dashboard & Customer 360 | `business_clv.py`, `clv_projection.py`, `decision_metrics.py` | `ml.prediction_review_records` | Tampil "Belum tersedia" bila belum approved | Formula & agregasi terhubung; belum ada skor CLV produksi yang approved. |
| 8 | **Propensity Scoring** | `BLOCKED` (Prod) / `PARTIAL` (Dev) | Detail review & input NBA | `propensity_*`, `nba/serving.py` | `ml.prediction_review_records` | Fail-closed tanpa approval | Teruji di pipeline dev & E2E sintetis; menunggu model produksi approved. |
| 9 | **Next-Best-Action (NBA)** | `COMPLETE` (Engine/API) / `PARTIAL` (Param EV) | Kartu rekomendasi & override | `/decisions/next-best-actions/evaluate`, `nba/engine.py` | `dec.nba_decisions`, `gov.decision_traces` | Fail-closed `NO_ACTION` bila input/izin kurang | E2E & UAT dry-run PASS; parameter EV masih `PROVISIONAL`. |
| 10 | **Personalized Nudge** | `COMPLETE` | Draft pesan & guardrail | `services/decision/nudge/` (template whitelist + safety) | `load_campaign_fact_package` (non-PII) | Fail-closed bila variabel hilang | Sesuai brief (template, bukan LLM); tanpa pengiriman eksternal. |
| 11 | **Campaign Management** | `COMPLETE` | Campaign Workspace | `/campaigns` (`Draft → PendingApproval → Approved → Active`) | `act.campaigns`, `act.batch_jobs` | Launch sebelum approval ditolak `409` | Teruji di E2E & UAT dry-run. |
| 12 | **Experimentation** | `PARTIAL` (`BLOCKED` Worker Prod) | Hasil pembagian A/B & holdout | `holdout.py`, `worker/tasks.py` (`channel_simulator=true`) | `act.campaign_contact_history` | `control_exposure_count=0`, `external_delivery=false` | Lulus lokal; worker persisten terblokir di Vercel Serverless. |
| 13 | **Conversion & Revenue Attribution** | `PARTIAL` (Menunggu Outcome Nyata) | Panel pengukuran kampanye | `uplift.py`, `/monitoring/measurements`, `worker/tasks.py` | `msr.campaign_measurements` | `AWAITING_OUTCOMES` tanpa angka karangan | Logic & API teruji; belum ada data konversi produksi nyata. |
| 14 | **Revenue Forecasting** | `COMPLETE` (API & UI) | `RevenueForecastPanel.tsx` | `GET /forecasts` ↔ `projector.py` | `msr.campaign_measurements`, `source.transactions` | Label `ASSUMPTION_ONLY` + empty state jujur | `test_forecasts_api.py` (3/3) + `test_forecasting.py` (37/37) + web build PASS. |
| 15 | **Model & Strategy Monitoring** | `COMPLETE` | Monitoring Dashboard & Metrics | `/monitoring/dashboard`, `/monitoring/metrics`, `/monitoring/drift` | `ml.model_drift_metrics`, `stg.pipeline_runs` | Tidak klaim model aktif tanpa `usage_approved` | Teruji di E2E & unit tests. |
| 16 | **Privacy, Consent & Audit** | `COMPLETE` | Audit Trail & Reconstruction | `AuditMiddleware`, `/audit/*`, `/governance/reconstruct/*`, `runtime_roles.sql` | `gov.audit_event` (immutable), `source.consent_events` | Fail-closed consent, column-level non-PII grants, RBAC | `test_allowlist.py` & E2E reconstruction PASS. |

---

## 4. Model Governance & Approval Status

- **Implementasi Teknis:** Lengkap dan teruji (`POST /model-predictions/runs/import`, `POST /runs/{id}/review`, `POST /runs/{id}/usage`).
- **Separation of Duties (SoD):** Pengunggah/pembuat model ditolak `409 Conflict` bila mencoba mereview run sendiri.
- **Usage Approval:** Hanya `admin` yang dapat menyetujui atau mencabut izin pakai (`403 Forbidden` untuk non-admin). Review teknis tidak otomatis mengaktifkan serving.
- **Status Model Produksi Saat Ini:** **BELUM ADA MODEL PRODUKSI YANG DISETUJUI (`usage_approved = true`)**. Seluruh pengujian alur positif menggunakan artefak sintetis berlabel di environment terisolasi.

---

## 5. Customer 360 & Sumber Data

- **Integrasi & Provenance `crm_customers.csv`:**
  - **File sumber:** `crm_customers.csv` (root repo, di-gitignore dan tidak pernah di-commit ke Git).
  - **SHA-256:** `3cfb6c58906e5d50c673f99ecc8fba880acc11d1545cd8a6ea93e3bbf71f5c19`
  - **Validasi sumber:** 2.440 baris, 0 `crm_customer_id` kosong, 0 duplikat, seluruh header wajib valid.
  - **Metode pemilihan deterministik:** `sorted_crm_customer_id_asc_first_100` (tepat 100 customer pertama berdasarkan urutan naik `crm_customer_id`).
  - **Verifikasi ingest & API (`scripts/ingest_crm_csv_100.py`, `tests/data/test_crm_csv_100_ingest.py`):** 100 record berhasil di-ingest ke database SQLite terisolasi (`source.crm_customers`, `identity.golden_customers`, `customer360.profile_snapshots`, `core.customers`) dengan provenance tersimpan di `stg.ingestion_batches`, seluruh identitas berstatus `PROVISIONAL`, CLV/churn tetap `null` (fail-closed), dan diverifikasi melalui `/customers/golden/page` (100), `/customers/golden/summary` (100), `/customers/golden/export` (100 baris CSV), serta `/customers` + search.
  - **Catatan database lokal/staging:** Eksekusi ingest ke PostgreSQL lokal/staging belum dijalankan karena PostgreSQL/Docker lokal tidak aktif pada `localhost:5432`; jalankan `python scripts/ingest_crm_csv_100.py` pada lingkungan PostgreSQL lokal/staging terotorisasi (Production tidak disentuh).
- **Provenance & Labeling:** Golden Customer 360 membaca langsung dari `customer360.profile_snapshots` + `segmentation.rfm_lifecycle_snapshots` melalui API `/customers/golden/*` dan menampilkan badge **Data Contoh** bila gerbang simulasi aktif (`is_simulated: true`).
- **Ekspor CSV:** `GET /customers/golden/export` menghasilkan CSV yang identik dengan query & filter `/customers/golden/page`, dengan sanitasi formula injection (`=`, `+`, `-`, `@`).

---

## 6. Revenue Forecasting & Business Outputs

- `GET /forecasts` kini terhubung langsung ke `services/decision/forecasting/projector.py` (`project_revenue`):
  - Tanpa pengukuran `COMPUTED`: mengembalikan `AWAITING_OUTCOMES` (`scenarios: null`).
  - Pengukuran ada tetapi `source.transactions` atau jumlah treatment kosong: mengembalikan `INSUFFICIENT_BASELINE_DATA` (`scenarios: null`).
  - Data lengkap: menghitung 3 skenario (`conservative`, `base`, `optimistic`) untuk horizon 1–3 bulan dengan `label: "ASSUMPTION_ONLY"`, `assumptions`, `data_source`, `model_status`, dan `is_simulated`.
- UI `web/src/RevenueForecastPanel.tsx` menampilkan grafik batang baseline vs kampanye, kartu KPI 3 skenario (IDR), sumber data, daftar asumsi, serta empty state yang jelas bila data belum mencukupi.

---

## 7. Business UAT (10 Skenario Berurutan)

- **Dokumen Resmi:** `docs/DEMO_AND_UAT_MASTER_GUIDE.md` (10 skenario UI + alur bisnis `UAT-B01` s.d. `UAT-B10`) dan `docs/BUSINESS_UAT_CHECKLIST.md` (14 skenario rinci).
- **Status Pengujian Independen (Tester Bukan Pembuat Kode):** **`NOT VERIFIED` (0/10 dilaksanakan oleh penguji independen manusia)**.
- **Status Pengujian Otomatis Developer (Sandbox Lokal):** `uat_dry_run.py` 14/14 PASS + `test_e2e_demo_flow_smoke.py` PASS.

---

## 8. Akun Demo & Role Access

Empat akun demo resmi dikelola oleh `api/demo_accounts.py` (password hanya lewat environment variable, tidak ada password di repo):

| Role | Email Resmi | Variabel Password | Status Login |
| --- | --- | --- | --- |
| `admin` | `admin.demo100@example.com` | `$DEMO_ADMIN_PASSWORD` | Terverifikasi di test otomatis (`test_demo_accounts.py` PASS); perlu verifikasi ulang di live staging saat demo. |
| `analyst` | `analyst.demo100@example.com` | `$DEMO_ANALYST_PASSWORD` | Terverifikasi di test otomatis (`test_demo_accounts.py` PASS). |
| `operator` | `operator.demo100@example.com` | `$DEMO_OPERATOR_PASSWORD` | Terverifikasi di test otomatis (`test_demo_accounts.py` PASS). |
| `campaign_manager` | `campaign.demo100@example.com` | `$DEMO_CAMPAIGN_MANAGER_PASSWORD` | Terverifikasi di test otomatis (`test_demo_accounts.py` PASS). |

Catatan: `e2e-*@example.com` adalah akun sementara test otomatis (bukan akun demo aktif); `admin@example.com` adalah bootstrap admin.

---

## 9. Open Business Decisions

1. **Churn Window (90 vs 180 hari):** Diputuskan Mentor ke **90 hari WIB** (`FINAL_HANDOFF_CHRIST.md` §3); konfirmasi tertulis akhir dari dosen pembimbing bersifat opsional bila diminta saat sidang.
2. **Definisi `WIN_BACK`:** Diputuskan Mentor ke **Bab 1 `DORMANT` (181–365 hari)** (`target_definitions.md` §F), dikunci oleh `tests/decision/test_bab4_conformance.py`.
3. **Parameter Expected Value (EV) — `OPEN BUSINESS DECISION`:** `REVENUE_FACTOR_BY_ACTION` dan `INCENTIVE_COST_RULES` di `services/decision/nba/ev_calculator.py` masih berstatus **`PROVISIONAL`**; memengaruhi skor EV dan peringkat aksi NBA.
4. **Peta Kategori Bersebelahan (`ADJACENT_CATEGORIES`) — `OPEN BUSINESS DECISION`:** Masih **`PROVISIONAL`** di `api/decision_inputs.py`; memengaruhi kelayakan `CROSS_SELL`.
5. **Asumsi Peluruhan Efek Forecast (`effect_decay_per_month`) — `OPEN BUSINESS DECISION`:** Nilai 0.8/0.9/1.0 masih berupa asumsi skenario (`ASSUMPTION_ONLY`).

---

## 10. Hasil Pengujian, Blocker & Batasan

### Test & Build yang Benar-Benar Dijalankan

- `ruff check .` — **PASS**
- `black --check .` — **PASS**
- `mypy services api worker --ignore-missing-imports` — **PASS** (137 source files)
- `web`: `npm run build` (`tsc -b && vite build`) — **PASS**
- **Migration Rollback CI Fix (`scripts/verify_prediction_usage_migration_rollback.py`):**
  - Diperbaiki agar menguji urutan simetris penuh `0028 → 0027` (kolom authorization `0027` tetap ada, `customer_code` kembali `VARCHAR(32)`) → `0026` (kolom `0027` hilang) → `0027` → `0028` (`VARCHAR(64)`, default aman tanpa auto-approve).
  - `tests/test_migration_rollback_script.py` — **PASS** (memverifikasi rantai Alembic `0026 → 0027 → 0028` dan head tunggal).
  - Eksekusi live PostgreSQL (`python scripts/verify_prediction_usage_migration_rollback.py`): **belum dapat dijalankan lokal** karena PostgreSQL/Docker tidak aktif pada `localhost:5432`; akan diverifikasi langsung oleh GitHub Actions CI.
- **Playwright E2E (`web/e2e/`):**
  - Root cause 7 kegagalan sebelumnya ditemukan & diperbaiki di `web/src/App.tsx` (penambahan runtime shape guard pada `/decisions/summary`, `/monitoring/metrics`, `/forecasts` agar respons non-objek tidak menyebabkan crash render React) serta penyelarasan ekspektasi teks UI pada `customer_csv_export.spec.ts` dan `golden_snapshot_dashboard_and_360.spec.ts`.
  - Hasil aktual 4 spec UI (`customer_csv_export.spec.ts`, `customer_search_and_monitoring.spec.ts`, `golden_snapshot_dashboard_and_360.spec.ts`, `model_usage_permission.spec.ts`): **13 passed, 0 failed** (13.7s).
  - `e2e/rbac.spec.ts` (8 test): membutuhkan live backend API + `E2E_TEST_PASSWORD` (belum dijalankan lokal tanpa PostgreSQL/live backend).
- `pytest` (suite target & regresi pada SQLite terisolasi: E2E demo flow, forecasting API + projector, Golden export/page/summary, prediction usage lifecycle, migration rollback chain, 4-role demo accounts, deploy staging seed, security allowlist) — **PASS**
- **Verifikasi CI GitHub Actions Terbaru (ALL GREEN):**
  - **Workflow Run:** `https://github.com/mosessatriyo23/vteki-customer-intelligence/actions/runs/48027957739` (commit `3e37f0c9404b1ef99e69ae897d1882455ef53824` pada branch `marvin/revision-integration`)
  - **Quality, Security and Backend Tests (`147345304590`):** **PASS (4m53s)** — Ruff, Mypy, Black, Security Allowlist, Python Unit & Integration Tests, PostgreSQL Migrations (`0028_expand_customer_code`), Alembic Heads, Populated Historical DB Upgrade, Migration 0027/0028 Upgrade & Rollback (`verify_prediction_usage_migration_rollback.py`), Least-Privilege Runtime Roles, PostgreSQL Audit/Role Isolation + 100-Customer CSV Ingest (`test_postgres_csv_ingest_100.py`), Bootstrap CI Admin, `scripts/seed_schemathesis_ci.py`, serta Schemathesis Coverage, Fuzzing, dan Stateful Tests (`schemathesis-report` artifact).
  - **Frontend RBAC End-to-End Tests (`147345304157`):** **PASS (1m27s)** — seluruh 21 Playwright E2E test lulus.
  - **Frontend Production Build (`147345304790`):** **PASS (14s)** — `tsc -b && vite build`.
- **Status Staging Neon & Vercel (Jujur / Tanpa Klaim Palsu):**
  - Integrasi 100 customer dari `crm_customers.csv` telah diverifikasi secara deterministik pada database SQLite terisolasi (`tests/data/test_crm_csv_100_ingest.py`) dan pipeline identik telah diverifikasi pada PostgreSQL 15 di CI (`tests/integration/test_postgres_csv_ingest_100.py`).
  - **Belum di-ingest ke Neon staging / belum diverifikasi pada live Vercel deployment** karena target database staging Neon non-production memerlukan konfirmasi eksplisit serta kredensial staging terpisah (Neon Production tidak disentuh dan deployment Vercel tidak dilakukan pada revisi ini).
  - **Prosedur Aman Ingest ke Neon Staging (Setelah Branch Staging Dikonfirmasi Bukan Production):**
    1. Pastikan branch Neon target adalah branch **staging/non-production** terpisah (`APP_ENV=staging`, bukan `production`).
    2. Ekspor `DATABASE_URL` dan `MIGRATION_DATABASE_URL` menunjuk ke branch staging tersebut (jangan pernah simpan di repo).
    3. Jalankan `alembic upgrade head` lalu pastikan `alembic heads` menampilkan `0028_expand_customer_code`.
    4. Pastikan `crm_customers.csv` (SHA-256 `3cfb6c58906e5d50c673f99ecc8fba880acc11d1545cd8a6ea93e3bbf71f5c19`) berada di root repo (ter-gitignore).
    5. Jalankan `python scripts/ingest_crm_csv_100.py` (idempoten, transaksional dengan rollback otomatis bila gagal, menolak berjalan bila `APP_ENV=production` atau `VERCEL_ENV=production`, tanpa mencetak PII).
    6. Verifikasi via API staging (`/customers/golden/page`, `/customers/golden/summary`, `/customers/golden/export`, `/customers`) bahwa tepat 100 customer berstatus `PROVISIONAL` dengan CLV/churn `null` tampil tanpa fixture fallback.
- `docs/christ_business/demo/uat_dry_run.py` (`VTEKI_DEMO_SYNTHETIC_FEED=true`) — **14/14 PASS** (sandbox lokal)

### Tidak Dapat Dijalankan Lokal / Blocker

1. **Live PostgreSQL Migration & Role Privilege Tests:** Docker Desktop daemon tidak aktif di mesin lokal; akan diverifikasi otomatis oleh GitHub Actions CI (`.github/workflows/ci.yml`).
2. **Business UAT Independen:** `NOT VERIFIED` (membutuhkan tester manusia non-developer).
3. **Model Produksi & Approval Manusia:** `BLOCKED` (artefak asli masih dev-only `SCHEMA_PARTIAL`, butuh review & usage approval manusia).
4. **Worker Persisten Produksi:** `BLOCKED` pada Vercel Serverless (butuh Render Background Worker / container).
5. **File `crm_customers(5).csv`:** Tidak ada di workspace repositori.

---

## 11. Cara Menjalankan Demo

Lihat panduan langkah demi langkah lengkap pada dokumen terpusat: [`docs/DEMO_AND_UAT_MASTER_GUIDE.md`](DEMO_AND_UAT_MASTER_GUIDE.md).

---

## 12. Handoff Teknis

- **Branch Kerja & Push:** `marvin/revision-integration`
- **Base `origin/main` SHA:** `01e80bac47770070ad9527156d519500d496becf`
- **Alembic Head:** `0028_expand_customer_code` (single head)
- **Keamanan Git:** Tidak ada secret, `.env`, `.agents/`, `.codex/`, atau `skills-lock.json` yang di-commit; tidak ada push/merge ke `main`; tidak ada deployment ke Vercel.
