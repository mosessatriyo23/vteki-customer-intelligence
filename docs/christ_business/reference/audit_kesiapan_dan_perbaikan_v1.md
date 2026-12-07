# LAPORAN AUDIT KESIAPAN SISTEM DAN PLAN PERBAIKAN V-TEKI v1.0

**Proyek:** V-TEKI Customer & Revenue Intelligence Platform (`custintel-berduaaja` / `vteki-customer-intelligence`)  
**Organisasi Target:** PT Nusantara Beauty & Wellness (100% Data Sintetis Akademik UKDW)  
**Penyusun Audit:** Senior Full-Stack Architect, System Auditor, & QA Lead  
**Tanggal Audit:** 7 Desember 2026 (WIB)  
**Target Berkas Tunggal:** `docs/christ_business/reference/audit_kesiapan_dan_perbaikan_v1.md`  
**Mode Audit:** *Read-Only Kode* — inspeksi mendalam terhadap kode sumber (`api/`, `worker/`, `services/`, `web/src/`), skema & migrasi PostgreSQL (`migrations/`), konfigurasi deployment (`vercel.json`, `render.yaml`, `.env.example`), kontrak integrasi (`contracts/`), serta dokumentasi (`docs/`).

---

## BAB 1: RINGKASAN EKSEKUSI & HASIL AUDIT WEB LIVE / KODE

### 1.1 Status Pengujian Browser & Kondisi Verifikasi Live

1. **Status Capability Browser Subagent:**
   - Tool/subagent `browser` tersedia di sistem, namun saat dieksekusi pada 7 Desember 2026 untuk membuka URL Production dan Staging, koneksi Chrome DevTools gagal dengan galat:
     `ENOENT: no such file or directory, open 'C:\Users\desem\AppData\Local\Google\Chrome\User Data\DevToolsActivePort'` (Chrome *remote debugging* tidak aktif pada mesin host).
2. **Prosedur Audit Pengganti (*Fallback* Sesuai Arahan Konfirmasi):**
   - Sesuai arahan konfirmasi teknis, seluruh audit dilakukan melalui **analisis kode statis mendalam** terhadap struktur *routing* React (`web/src/App.tsx`, `web/src/api.ts`, `web/src/GoldenSnapshotsPanel.tsx`, `web/src/components/GovernancePage.tsx`), kontrak endpoint backend FastAPI (`api/*.py`), worker orkestrasi (`worker/tasks.py`), konfigurasi deployment Vercel & Render (`vercel.json`, `render.yaml`), serta referensi status deployment pada `docs/james_platform/FINAL_HANDOFF_JAMES_2026-12-04.md` dan `docs/moses_data_ai/FINAL_HANDOFF_MOSES.md`.
   - **Target URL Terdokumentasi:**
     - **Production Resmi:** `https://vteki-customer-intelligence.vercel.app/` (kredensial uji yang diberikan operator: `admin.demo100@example.com`).
     - **Staging Resmi:** `https://vteki-customer-intelligence-three.vercel.app/` (lingkungan terisolasi `vteki-demo100-staging` untuk paket data sintetis `demo100`).
   - **Rekomendasi Verifikasi Akhir:** Setelah perbaikan prioritas diterapkan, **pengujian UI manual menggunakan browser biasa** ke kedua URL (Production dan Staging) dengan 4 peran RBAC wajib tetap dijalankan untuk memverifikasi *HTTP status code*, *console*, dan rendering aktual pasca-deploy Vercel.

### 1.2 Ringkasan Ketersediaan Layar UI & Status Konektivitas Backend–Frontend

| Modul / Layar UI | Route UI (`web/src/App.tsx`) | Endpoint Backend Terkait (`api/`) | Status Teknis Saat Ini (Berdasarkan Audit Kode & Konfigurasi) | Keterangan / Akar Masalah |
|---|---|---|---|---|
| **Executive Dashboard (`Ringkasan`)** | `/` (`page === 'dashboard'`, L1293–1730) | `GET /customers`, `GET /customers/golden`, `GET /campaigns`, `GET /governance/identity-reviews`, `GET /governance/nba-decisions`, `GET /monitoring/dashboard`, `GET /model-predictions/runs` | **Tersedia sebagian (banyak panel kosong / statis)** | Panel `Nilai pelanggan (CLV) & Churn` di-hardcode menampilkan *"belum dihitung"* (L1471–1475). Tidak ada `GET /decisions/summary` atau `GET /monitoring/metrics`. Panel `Ringkasan Model` menyembunyikan seluruh run `SINTETIS*` (L1663, L1679). Menampilkan chart `TOP KODE RFM` padahal RFM sudah diputuskan di luar MVP. Pada Vercel Production, `GET /customers` memfilter `SINTETIS%` sehingga CRM terlihat 0. |
| **Customer 360** | `/customers` (`page === 'customers'`, L1760–2816 & `GoldenSnapshotsPanel.tsx`) | `GET /customers`, `GET /customers/golden`, `GET /customers/fixture-sample` (DEV only), `GET /customers/{id}/provenance`, `GET /customers/golden/{id}/provenance` | **Tersedia (`Golden` aktif di Staging; Production kosong)** | Pada Production (`VERCEL=1`), `api/customers.py:75-88` memfilter `SINTETIS%` dan `L188-194` mengembalikan **`404`** untuk `/customers/fixture-sample` (di UI juga disembunyikan di non-DEV via `import.meta.env.DEV`, L2232). Pagination UI masih memanggil `limit=100` (belum memanfaatkan `/customers/golden/page` & `/customers/golden/summary` dari PR #105/#106). |
| **Rekomendasi NBA (`Decisions`)** | `/decisions` (`page === 'decisions'`, L3284–3575) | `GET /governance/nba-decisions`, `POST /decisions/next-best-actions/evaluate`, `POST /governance/nba-decisions/{id}/override` | **Fail-Closed (`NO_ACTION` & `EV = null`)** | `api/decisions.py:94-100` dan `worker/tasks.py:98-106` masih mengirim `None` untuk `consent_doc`, `complaint_tickets`, `eligibility`, `product_suitability`. Selain itu skor `CHURN` eksisting berstatus `SCHEMA_PARTIAL` dan tidak memuat CLV/propensity/lifecycle → `serving_ready = false`, `expected_value = null`, aksi selalu `NO_ACTION`. |
| **Customer Lifetime Value (CLV)** | Sub-panel di `Dashboard` (L1471–1475) & `CustomerProfile` (L2593–2596) | Belum ada endpoint `/clv`; bergantung pada `Customer.ltv` atau `source_record.clv_amount` | **Kosong (*Unwired / Blocked*)** | `services/data/models/business_clv.py` & `clv_projection.py` bersifat *development-only* dan memblokir keluaran (`None`) karena tabel **Retention Factor 12 bulan** belum diserahkan Moses serta `api/decision_inputs.py` hanya membacanya dari `source_record` pada run `CHURN` (yang belum mengisinya). |
| **Campaign Workspace** | `/campaigns` (`page === 'campaigns'`, L2818–3026 & `CampaignBuilder`, L4672–4852) | `GET /campaigns`, `POST /campaigns`, `POST /campaigns/{id}/request-approval`, `POST /campaigns/{id}/approve`, `POST /governance/campaigns/{id}/approval`, `POST /campaigns/{id}/launch` | **Tersedia (Simulasi terhalang saat audiens = 0)** | Workflow Draft → PendingApproval → Approved → Active berjalan dan terkunci ke kanal simulator `*_sim`. Namun saat dieksekusi `worker/tasks.py:118-123` memaksa `consent = UNKNOWN` dan 4 input `None`, sehingga `targetable_count = 0` & `sent_count = 0`. |
| **Attribution** | Tidak ada halaman khusus; hanya tabel `Campaign measurement` di `/` & `/monitoring` | `GET /monitoring/dashboard` (`campaign_measurements`), `GET /governance/observed-vs-incremental` | **Tidak Tersambung (`touchpoint.py` offline)** | `services/decision/attribution/touchpoint.py` ada dan teruji, tetapi **tidak ada endpoint API**, **tidak ada tabel DB** untuk touchpoint/konflik atribusi, dan **tidak ada layar Attribution** di `web/src/App.tsx`. |
| **Revenue Forecasting** | **Tidak ada route / komponen UI** | **Tidak ada endpoint `GET /forecasts`** di `api/` | **Belum Tersedia (*Unwired*)** | `services/decision/forecasting/projector.py` sudah siap, tetapi belum diekspos pada `api/main.py` maupun `web/src/api.ts` dan belum ada grafik proyeksi 1–3 bulan di `App.tsx`. |
| **Identity Reviews, Model Review & Audit Trail** | `/identity-reviews` (L3028), `/models` (L3921), `/monitoring` (L3577), `/governance` (`GovernancePage.tsx`) | `/governance/identity-reviews`, `/model-predictions/runs*`, `/audit/events`, `/governance/reconstruct/{id}` | **Tersedia (dengan gap UI & correlation)** | `ui_score_status_check.mjs` mencatat `scoreServingStatus` di `App.tsx:380-392` baru sesuai **7 dari 11 kondisi** (`pending_review`/`rejected` dicek lebih dulu daripada `SCORE_CONTRACT_NOT_SERVING`/`SCORE_EXPIRED`/`SCORE_CUSTOMER_MISMATCH`). Rantai audit `import → review → usage → NBA` memakai `correlation_id` terpisah antar-request. |

> **Temuan Konfigurasi Deployment Krusial (`vercel.json` vs `FINAL_HANDOFF_JAMES`):**  
> `vercel.json` mengarahkan `/api/(.*)` ke serverless Python `api/index.py`, sementara `render.yaml` juga mendefinisikan `vteki-api` dan `vteki-worker`. Untuk Vercel Production, `FINAL_HANDOFF_JAMES_2026-12-04.md` §5 butir 7 mencatat bahwa repo yang terhubung ke Vercel Production sempat berbeda/tertinggal, sedangkan `FINAL_HANDOFF_JAMES` §5 butir 1–2 mencatat runtime bug `/me` HTTP 500 (pada pengujian Moses di staging) dan *timeout* >90s pada Golden `limit=200`.

---

## BAB 2: MATRIKS KREDENSIAL DAN OTORISASI 4 PERAN DEMO V-TEKI

### 2.1 Sumber Enum RBAC & Mekanisme Provisioning

- **Definisi Peran Resmi di Database:** `migrations/versions/0001_platform_auth.py` (L36–42) menyisipkan tepat 4 baris peran ke tabel `core.roles`: `"admin"`, `"analyst"`, `"campaign_manager"`, `"operator"`.
- **Validasi API Pembuatan User:** `api/auth.py` (`UserCreate.roles`, L145) mengunci enum `Literal["admin", "analyst", "operator", "campaign_manager"]`.
- **Mekanisme Hash & Token:** `api/security.py` (L22–52) memakai `SHA-256` *pre-hash* + `bcrypt` (12 *rounds*) serta JWT `HS256` dengan TTL 30 menit (`ACCESS_TOKEN_TTL_MINUTES`).
- **Kebijakan Penyimpanan Kredensial:** Tidak ada password plaintext akun produksi/staging yang di-*commit* ke kode sumber (`api/bootstrap.py` membaca `BOOTSTRAP_ADMIN_EMAIL`/`BOOTSTRAP_ADMIN_PASSWORD`; `api/demo_accounts.py` membaca `DEMO_*_PASSWORD`). Password pada `.env.example` dan `.github/workflows/ci.yml` hanyalah placeholder lokal/CI.

### 2.2 Matriks Kredensial 4 Peran Demo & Otorisasi Endpoint

| Peran (`core.roles.name`) | Persona Bisnis | Email / Username Terlacak di Repo | Password di Repo / Env | Hak Akses Endpoint Utama (`require_roles`) | Status Ketersediaan Kredensial Demo |
|---|---|---|---|---|---|
| **`admin`** | System Administrator / Model Usage Decider | • `admin.demo100@example.com` *(diberikan operator untuk uji live; tidak tertulis di kode repo)*<br>• `decider.demo@example.com` *(default di `api/demo_accounts.py:45`, env `DEMO_ADMIN_EMAIL`)*<br>• `admin@example.com` *(default `.env.example:12`, env `BOOTSTRAP_ADMIN_EMAIL`)* | Password uji live (`[REDACTED_DEMO_PASSWORD]`) hanya di catatan uji operator; `api/demo_accounts.py` mewajibkan `DEMO_ADMIN_PASSWORD` (min 12 karakter) | **Akses penuh seluruh endpoint**, termasuk `POST /auth/users`, `GET /admin/health`, `PUT /customers/{id}/golden-identity`, `POST /model-predictions/runs/{id}/usage` (*grant/revoke* izin pakai), plus seluruh fungsi `analyst`, `operator`, dan `campaign_manager`. | **Tersedia untuk uji Admin** (akun `decider` terdefinisi di `api/demo_accounts.py`; `admin.demo100@example.com` dibuat di luar repo). |
| **`analyst`** | Data Scientist / ML Engineer | • `moses.author.demo@example.com` *(default `api/demo_accounts.py:31`, env `DEMO_AUTHOR_EMAIL`)*<br>• `moses.reviewer.demo@example.com` *(default `api/demo_accounts.py:38`, env `DEMO_REVIEWER_EMAIL`)* | **Tidak ada di repo** — wajib diset melalui `DEMO_AUTHOR_PASSWORD` & `DEMO_REVIEWER_PASSWORD` (min 12 karakter) saat menjalankan `python -m api.demo_accounts` | Baca seluruh data (`customers`, `golden`, `campaigns`, `nba-decisions`), `GET/POST /model-predictions/runs*`, `POST /runs/{id}/review`, `POST /decisions/next-best-actions/evaluate`, `GET /audit/*`, `GET /governance/reconstruct/{id}`, `GET /governance/model-drift`, `GET /governance/observed-vs-incremental`. **Ditolak (`403`)** pada `usage`, `identity-reviews`, dan approval/launch campaign. | **Spesifikasi Email Ada, Kredensial Belum Dihasilkan di Repo** (password harus disuntik via environment variable & `api/demo_accounts.py` dijalankan di lingkungan target). |
| **`operator`** | CS / Relationship Manager / Branch Staff | *Tidak ditemukan di `api/demo_accounts.py`, `scripts/`, `migrations/`, maupun `docs/`* | **Tidak ada** | Baca data (`customers`, `golden`, `campaigns`, `nba-decisions`), `GET /monitoring/dashboard`, serta **`GET /governance/identity-reviews` & `POST /governance/identity-reviews/{id}/resolve`**. **Ditolak (`403`)** pada `/model-predictions/*`, `/decisions/evaluate`, `/audit/*`, dan aksi approval campaign. | **Kredensial Belum Dihasilkan** (belum ada pada `DEMO_ACCOUNT_SPECS` maupun skrip seed mana pun). |
| **`campaign_manager`** | Business Approver / Campaign & NBA Manager | *Tidak ditemukan di `api/demo_accounts.py`, `scripts/`, `migrations/`, maupun `docs/`* | **Tidak ada** | Baca data (`customers`, `golden`, `campaigns`, `nba-decisions`), `GET /monitoring/dashboard`, **`POST /campaigns*`** (create, request-approval, approve, reject, launch), **`POST /governance/nba-decisions/{id}/override`**, `GET /governance/observed-vs-incremental`. **Ditolak (`403`)** pada `/model-predictions/runs/{id}/usage` dan `/identity-reviews/*`. | **Kredensial Belum Dihasilkan** (belum ada pada `DEMO_ACCOUNT_SPECS` maupun skrip seed mana pun). |

> **Temuan Konflik RBAC (`campaign_manager` pada `usage_approved`):**  
> Spesifikasi FRD §4.2 (yang dirujuk `conteks.md`) menyatakan model diajukan `analyst` dan disetujui oleh **`campaign manager` / `admin`**. Namun implementasi aktual di `api/model_predictions.py:506` (`require_roles("admin")`), `web/src/App.tsx:1120` (`canDecideUsage={user.roles.includes('admin')}`), dan `web/src/components/GovernancePage.tsx:127` membatasi izin pakai model (`usage_approved`) **hanya untuk peran `admin`**, sehingga peran `campaign_manager` saat ini ditolak (`403 Forbidden`).

---

## BAB 3: ANALISIS AKAR MASALAH TEKNIS BE & GOVERNANCE

### 3.1 Akar Masalah Layar Kosong, `NO_ACTION`, dan *Fail-Closed* Governance

#### A. Model Governance, Loader `load_serving_score_row`, dan `serving.py`
Pemeriksaan terhadap `api/decision_inputs.py`, `api/model_predictions.py`, `api/decisions.py`, `worker/tasks.py`, dan `services/decision/nba/serving.py` menunjukkan bahwa perilaku layar kosong / `NO_ACTION` **bukan bug crash**, melainkan mekanisme **fail-closed berlapis** yang memblokir data tidak lengkap:
1. **Skor `CHURN` Aktual Berstatus `SCHEMA_PARTIAL` dan Tidak Lengkap:**
   - `load_serving_score_row()` (`api/decision_inputs.py:69-140`) mengambil catatan `prediction_type == "CHURN"` terbaru per Golden Customer ID berdasarkan instans waktu `(cutoff_at, imported_at, id)`.
   - Loader mengambil `propensity_purchase`, `propensity_renew`, `clv_amount`, `clv_tier`, dan `lifecycle_stage` dari kolom JSON `record.source_record` (L113–117). Producer `CHURN` Moses saat ini tidak menyertakan field CLV, propensity, dan lifecycle serta berstatus kontrak `SCHEMA_PARTIAL` (`MOSES_CURRENT_HANDOFF.md` L86; `D5_NBA_INPUT_CONTRACT.md` L41–44).
   - Di dalam `lookup_scores()` (`services/decision/nba/serving.py:221-310`), skor langsung ditolak secara berurutan jika: (a) baris kosong → `SCORE_ROW_MISSING`, (b) `customer_id != customer_ref` → `SCORE_CUSTOMER_MISMATCH`, (c) `contract_status in {"SCHEMA_PARTIAL", "INVALID_SCORE"}` → `SCORE_CONTRACT_NOT_SERVING` (L258–259), (d) `review_status != "reviewed"` → `MODEL_RUN_NOT_REVIEWED`, (e) `reviewed_by` kosong atau sama dengan `submitted_by` / `model_author` → `MODEL_RUN_REVIEWED_BY_SUBMITTER` (*Separation of Duties*, L262–267), (f) `usage_approved is not True` → `MODEL_USAGE_NOT_APPROVED` (L268–269), (g) ada dari 8 `REQUIRED_SCORE_FIELDS` yang kosong → `SCORE_FIELDS_INCOMPLETE` (L271–275), atau (h) nilai di luar rentang / kedaluwarsa > 30 hari dari `cutoff_at` → `SCORE_VALUES_INVALID` / `SCORE_EXPIRED`.
2. **Empat Sumber Non-Skor Masih Terputus (`None`) di API & Worker:**
   - Pada `api/decisions.py:90-104` dan `worker/tasks.py:94-112`, pemanggil memang sudah menyambungkan `load_contact_history(...)`, tetapi **keempat argumen lain masih dikirim sebagai `None`**:
     - `consent_doc=None`
     - `complaint_tickets=None`
     - `eligibility=None`
     - `product_suitability=None`
   - Pada `evaluate_customer()` (`services/decision/nba/serving.py:533-554`), keberadaan nilai `None` memicu pengembalian `DecisionOutput(..., record=None, unavailable_sources=('consent', 'complaint_history', 'eligibility', 'product_suitability'))`. Akibatnya `serving_ready` bernilai `False`, `expected_value` bernilai `None`, `no_action_reason = "INPUT_SOURCE_UNAVAILABLE"`, dan aksi selalu `NO_ACTION` **bahkan ketika skor model berstatus `SCORE_READY`**.
   - Hal yang sama terjadi pada `worker/tasks.py:118-122` yang memaksa `consent_doc` kampanye ke `"global_consent": {"status": "UNKNOWN"}` → seluruh audiens kampanye terblokir oleh K-10 fail-closed (`targetable_count = 0`).
3. **Konflik Otorisasi *Separation of Duties* (SoD):**
   - Review run (`POST /model-predictions/runs/{run_id}/review`, `api/model_predictions.py:560-608`) dapat dilakukan oleh `"admin"` atau `"analyst"` asalkan `actor.id != run.submitted_by` (HTTP 409 jika sama).
   - Keputusan izin pakai (`POST /model-predictions/runs/{run_id}/usage`, `api/model_predictions.py:494-558`) memverifikasi `run.review_status == "reviewed"` dan `run.reviewed_by not in (run.submitted_by, payload.model_author)` (HTTP 409 jika melanggar). Namun endpoint ini hanya mengizinkan role `"admin"` (L506), belum mengizinkan `"campaign_manager"` seperti tertulis pada `conteks.md` (FRD §4.2).
4. **Isolasi Data Sintetis pada Vercel Production (`api/customers.py`):**
   - Ketika `VERCEL == "1"` atau `APP_ENV == "production"`, `list_customers()` (`api/customers.py:75-88`) menetapkan `should_exclude_synthetic = True` secara default (mengecualikan baris berawalan `SINTETIS%`), dan `_ensure_fixture_customers_available()` (`api/customers.py:188-194`) memblokir endpoint `/customers/fixture-sample` dengan `HTTP 404`. Ini menjelaskan mengapa halaman Customer 360 dan Dashboard di Production terlihat kosong (0 pelanggan) bila belum ada data non-sintetis yang masuk ke `core.customers` atau `customer360.profile_snapshots`.

#### B. Customer Lifetime Value (`services/data/models/business_clv.py` & `clv_projection.py`)
1. **Ketergantungan Eksplisit pada *Retention Factor* 12 Bulan:**
   - `calculate_business_clv()` (`services/data/models/business_clv.py:13-62`) menerima 5 argumen wajib (`historical_spend_12m`, `average_transaction_value`, `frequency_per_month`, `retention_factor`, `transaction_count`) dan menerapkan formula:
     $$\text{CLV} = \text{Historical\_Spend\_12m} + (\text{Avg\_Txn\_Value} \times \text{Freq\_Per\_Month} \times 12 \times \text{Retention\_Factor})$$
   - Fungsi memblokir asumsi nilai default `0.7` ataupun proxy `1 - churn90` (L4–6, L22), serta menetapkan tier `INSUFFICIENT_HISTORY` bila `transaction_count < 2` atau `clv < 200_000`, `SILVER` (`< 500_000`), `GOLD` (`< 1_000_000`), dan `PLATINUM` (`>= 1_000_000`).
   - Wrapper `services/data/models/clv_projection.py:30-166` memblokir perhitungan proyeksi & tier (`clv_total = None`, `tier = None`, `retention_scope_provenance = "missing_blocked"`) jika `retention_factor` belum dipasok. Sampai audit ini dibuat, **tabel *Retention Factor* empiris 12 bulan per segmen lifecycle belum diproduksi** (`target_definitions.md` §2.3 & §7.5 tetap berstatus `PENDING` pada Moses).
2. **Rekonsiliasi Formula *Gross Revenue* vs *Actual Revenue*:**
   - Mentor V-TEKI (3 Des 2026) menyetujui tafsir di `target_definitions.md` v1.5 §2.1–2.2 bahwa *"Gross Revenue"* dalam Requirement berarti **pendapatan yang diterima bisnis sebelum margin/biaya operasional, setelah diskon dan refund** (`actual_revenue = net_amount - refund_amount`, dengan `net_amount = gross_amount - discount_amount`).
   - Namun pada `services/data/models/clv_projection.py:9-17`, jalur `project_clv()` masih membaca agregat `gross_amount` (sebelum diskon/refund), sedangkan jalur usulan `project_clv_actual_revenue()` (`L119-166`) masih menandai `"availability_time_status": "UNPROVEN"` dan `production_ready=False`, sehingga belum ada nilai CLV produksi yang dialirkan ke tabel `core.customers.ltv` maupun `ml.prediction_review_records.source_record`.

#### C. Revenue Forecasting (`services/decision/forecasting/projector.py`) & Attribution
- **Revenue Forecasting (`projector.py`):** Implementasi domain murni sudah lengkap melalui fungsi `project_revenue()` (L92–194) dan `project_from_uplift()` (L197–223) untuk horizon **1–3 bulan** (`MIN_HORIZON_MONTHS = 1`, `MAX_HORIZON_MONTHS = 3`), menghasilkan `ForecastResult` lengkap dengan `assumptions` eksplisit dan flag `is_provisional`.
- **Akar Masalah Kekosongan di Aplikasi:** Router FastAPI di `api/main.py` (`L148-158`) **tidak mendaftarkan endpoint `/forecasts`** sama sekali, tidak ada endpoint agregat `/decisions/summary` maupun `/monitoring/metrics` pada `api/decisions.py` dan `api/monitoring.py`, dan `web/src/api.ts` tidak memiliki metode klien HTTP untuk forecasting maupun attribution.
- **Last-Touch Attribution (`services/decision/attribution/touchpoint.py`):** Fungsi domain murni sudah ada, tetapi belum memiliki skema tabel PostgreSQL maupun router API; layar UI hanya menampilkan ringkasan `observed_value` vs `incremental_value` dari `msr.campaign_measurements` (`api/governance.py:302-321`, `api/monitoring.py:154-165`).

### 3.2 Penyelarasan Parameter Bisnis Terkunci (Gate A Approved)

| Parameter Terkunci | Nilai/Aturan di `target_definitions.md v1.5` (Gate A) | Implementasi di Kode Sumber | Status Penyelarasan |
|---|---|---|---|
| **Churn Window (Horizon Prediksi & Label)** | **90 hari kalender WIB** ke depan `(prediction_date, prediction_date + 90d]`; cohort 365 hari dengan 3 *negation events* (POS `COMPLETED`/`PARTIAL_REFUND`, kunjungan `COMPLETED`, `RENEWAL`). | • `services/data/models/labels.py`: `horizon_days: int = 90` (L32), `CHRIST_VERSION = "christ-churn90-three-events-dev-1.2"` (L12), validasi ketat `if christ_events and horizon_days != 90: raise ValueError(...)` (L51–52).<br>• `services/data/models/churn_inference.py:27` & `evaluator.py:17`: `_HORIZON_DAYS = 90`.<br>• `services/decision/nba/engine.py:108`: `DEFAULT_SCORE_VALIDITY_DAYS = 30`. | **Siap & Selaras 90 Hari** *(Catatan sisa di `labels.py`: dukungan mode `christ_events=True` sudah ada, tetapi artifact `churn` tersimpan lama masih memakai versi dev lama).* |
| **Segmen `WIN_BACK_OFFER`** | Mengikuti definisi lifecycle Bab 1: **`DORMANT` (181–365 hari pasif)**, CLV tier `GOLD`/`PLATINUM`, belum ada tawaran aktif. Kontradiksi teks Bab 4 ("91–180 hari") ditolak atas konfirmasi Mentor (30 Nov 2026) dan kode Moses `snapshot.py`. | • `services/decision/nba/evaluator.py:196-204`: `lifecycle == "DORMANT" and clv_tier in ("GOLD", "PLATINUM") and not eligibility.has_active_win_back_offer`.<br>• `services/decision/nba/catalogue.py:355-384`: `"Lifecycle = DORMANT (>= 181 hari tanpa aktivitas)"`.<br>• Dikunci test `TestWinBackFollowsBab1LifecycleWindow` di `tests/decision/test_bab4_conformance.py`. | **Terkunci & Selaras Bab 1 (`DORMANT` 181–365d)** |
| **Expected Value (EV)** | $\text{EV} = \text{Propensity} \times \text{Expected\_Revenue} \times \text{Action\_Weight} - \text{Incentive\_Cost}$; ambang **`min_ev_threshold = Rp 1.000,00`** (`BELOW_MIN_EV`); bobot & faktor pendapatan berstatus **PROVISIONAL**. | • `services/decision/nba/ev_calculator.py:72-113`: `calculate_expected_value()` dengan `EV_ROUNDING_DIGITS = 2`; `REVENUE_FACTOR_BY_ACTION` (L43–55); `INCENTIVE_COST_RULES` (L58–64).<br>• `services/decision/nba/engine.py:87`: `DEFAULT_MIN_EV_THRESHOLD = 1000.0`; `L510-531` memilih `NO_ACTION` bila `EV < self.min_ev_threshold`. | **Terkunci & Selaras** *(Parameter numerik tetap ditandai `PROVISIONAL` sampai kalibrasi eksperimen nyata).* |

### 3.3 Ringkasan Dokumen Tata Kelola & Handoff Lintas Tim (`docs/`)

| Kelompok Dokumen | Ringkasan Poin Kunci & Status Terkini |
|---|---|
| **`docs/christ_business/approved/`** (`target_definitions.md v1.5`, `reason_taxonomy.md`, `INTG_v1.0_BASELINE.md`, `GATE_A_REVIEW_REQUEST`, `FINAL_HANDOFF_CHRIST.md`) | Gate A (`target_definitions.md v1.5` & `reason_taxonomy.md`) dan Gate 2 Baseline (`INTG-v1.0` untuk K-06 s/d K-11) telah **DISETUJUI Kak Gio (3 Des 2026)**. `target_definitions.md` menetapkan churn 90 hari WIB, 3 *negation events*, CLV `actual_revenue`, 9 segmen lifecycle (recency primer, RFM di luar MVP), konformansi Bab 4, dan *channel-level + global opt-out*. Butir data (*Retention Factor 12m*, `replenishment_cycle_days`, ambang KPI empiris, jadwal UAT resmi) sengaja tetap berlabel **PENDING**. `FINAL_HANDOFF_CHRIST.md` merinci status Modul A & Modul B sebagai pekerjaan outstanding. |
| **`docs/christ_business/integration/` & `demo/`** (`D5_NBA_INPUT_CONTRACT.md`, `HANDOFF_JAMES_MARVIN.md`, `UI_SCORE_STATES_SPEC.md`, `UAT_PLAN.md`, `UAT_HASIL_DRY_RUN.md`) | Menetapkan input minimum D5 (tanpa mode terbatas per aksi di tahap 1), spesifikasi 3 keadaan skor UI (`SCORE_MISSING`, `SCORE_PRESENT_NOT_APPROVED`, `SCORE_READY`), skrip verifikasi `ui_score_status_check.mjs` (UI saat ini lulus 7/11 kondisi), dan hasil dry run UAT sandbox lokal (**11 PASS, 3 TERHALANG pada UAT-01/10/13, 0 FAIL**), sementara UAT resmi lingkungan deploy masih `BELUM DIJALANKAN`. |
| **`docs/christ_business/reference/`** (`catatan.md` s/d `catatan8.md`, `Requirement_Capstone.md`) | Logbook lengkap iterasi Minggu 1–16: penguatan test menjadi **1.021 passed** (`tests/decision/`) + **107 passed** (`reference/test/`), penyesuaian `catatan5.md`–`catatan7.md` atas arahan Bab 4 & WIN_BACK Bab 1, serta manifest hash kanonik SHA-256 (`catatan8.md`). |
| **`docs/moses_data_ai/`** (`MOSES_CURRENT_HANDOFF.md`, `FINAL_HANDOFF_MOSES.md`, `DEMO_JALAN_B_RUNBOOK.md`, `FINAL_DEMO_AUDIT_2026-12-03.md`) | Paket sintetis `demo100` (`fixtures/demo_packages/SINTETIS-demo100-20261203.zip`, 100 profil/segmen seluruhnya `PROVISIONAL`, 803 transaksi) telah dipublish ke Neon Staging `vteki-demo100-staging` (bukan Production). Alur `reason_display` pengisian bertahap (`reason_taxonomy.md` §7) telah diuji offline pada 50.640 baris dev. Namun skor produksi yang lengkap, model propensity terkalibrasi siap-serving, dan tabel Retention Factor 12m belum tersedia. |
| **`docs/james_platform/`** (`FINAL_HANDOFF_JAMES_2026-12-04.md`, `DEMO_SKOR_SINTETIS_RUNBOOK.md`) | Menyediakan router `/customers/golden` (diperkuat PR #105 `/summary` dan PR #106 `/page` di backend), `api/decisions.py`, `api/model_predictions.py`, serta kontrol keamanan DB least-privilege. Blocker terbuka: galat `/me` HTTP 500 pada pengujian staging, latensi `limit=200`, belum tersambungnya 4 feed NBA (`consent`, `complaint`, `eligibility`, `product_suitability`), dan ketidaksinkronan repo Vercel Production. |

---

## BAB 4: AUDIT STRUKTUR KOMPONEN FRONTEND (`web/src/App.tsx`)

Berkas utama antarmuka frontend (`web/src/App.tsx`) berukuran **4.997 baris** dalam bentuk satu SPA React TypeScript besar (*monolithic component file*), didukung `web/src/api.ts` (283 baris), `web/src/GoldenSnapshotsPanel.tsx` (357 baris), dan `web/src/components/GovernancePage.tsx` (399 baris).

### 4.1 Peta Rentang Baris Utama `web/src/App.tsx`

| Rentang Baris | Fungsi / Komponen Utama | Tanggung Jawab Antarmuka |
|---|---|---|
| `L1–50` | Imports & Dependencies | Ikon `lucide-react`, helper API (`api`, `getStoredToken`, `storeToken`), `GoldenSnapshotsPanel`, `GovernancePage`, `auditDescriptions`. |
| `L52–138` | Routing Enum & Domain UI Types | `Page` (`dashboard`, `customers`, `campaigns`, `reviews`, `decisions`, `monitoring`, `governance`, `models`), `pagePaths`, `pageFromPath()`, tipe `Customer`, `Campaign`, `IdentityReview`, `Decision`. |
| `L139–460` | Data Mappers, Score States & Helpers | `mapCustomer`, `mapGoldenSnapshotToCustomer`, `mapFixtureCustomer`, `mapCampaign`, `mapReview`, `mapDecision`, `scoreAvailabilityLabel` (L364–378), **`scoreServingStatus` (L380–392)**, `describeNbaReason` (L409–451), `formatMeasurementValue`. |
| `L462–1158` | **`App()` — State Management, Auth & Shell** | Sinkronisasi URL `popstate`, `refreshWorkspace()` (`Promise.all` memuat 7 API sekaligus), polling batch job kampanye setiap 2,5 detik, aksi `saveCampaign`, `transitionCampaign`, `evaluateNBA`, `applyHumanOverride`, RBAC guard flags (`L830–835`), Sidebar & Topbar (`L840–1008`), serta switch halaman utama (`L1020–1130`). |
| `L1160–1292` | Helpers Tampilan & Reason Display | `formatShortIndonesianDateTime`, `CAMPAIGN_STATUS_LABELS`, `explainPredictionReason`, `readReasonDisplay` (spec A9), `reasonStageLabel`, `NavItem`, `PageHeading`. |
| `L1293–1730` | **`Dashboard()` (`/` — Ringkasan Eksekutif)** | Hero banner, 4 KPI metric cards (`L1389–1418`), panel Golden Snapshot + provenans + KPI (CLV & Churn hardcoded *"belum dihitung"*, L1471–1475) + chart `DISTRIBUSI LIFECYCLE` & `TOP KODE RFM` (`L1478–1517`), panel `HASIL KAMPANYE`, `KUALITAS MODEL` (PSI), antrean review & kampanye, `Ringkasan Model` (memfilter run non-SINTETIS), serta tabel 5 `Pelanggan terbaru`. |
| `L1732–2816` | `Metric()`, **`CustomerPage()`** (`L1760–2455`), `CustomerTable()` (`L2457–2540`), **`CustomerProfile()`** (`L2542–2816`) | Tab sumber `Data Sistem`, `Golden Snapshot`, dan `Fixture Demo` (hanya `import.meta.env.DEV`), pencarian & filter segmen/batch/status, ekspor CSV, paginasi sisi-klien (10/halaman), panel detail profil Customer 360 + Golden Snapshot + Provenance & Consent note (`L2807–2812`). *(Diikuti `<GoldenSnapshotsPanel>` dari `GoldenSnapshotsPanel.tsx` di L1069.)* |
| `L2818–3026` | **`CampaignPage()` (`/campaigns`)** | Filter status, pencarian, 3 kartu ringkasan, tabel kampanye dengan workflow `Ajukan Approval`, `Setujui`, `Tolak`, `Jalankan Simulasi` (`*_sim`), serta ringkasan hasil simulasi & pengukuran. |
| `L3028–3282` | **`IdentityReviewPage()` (`/identity-reviews`)** | Antrean tinjauan identitas manual khusus peran `admin`/`operator`, form tambah kasus baru, progress bar confidence, dan tombol `Setujui Digabungkan` / `Tolak Gabung Identitas`. |
| `L3284–3575` | **`DecisionPage()` (`/decisions` — NBA Cards)** | Form `Cek rekomendasi pelanggan` (`POST /decisions/next-best-actions/evaluate`), filter tab status, grid **NBA Cards** (`L3424–3511`), tombol salin Golden ID, serta modal `HUMAN OVERRIDE` (`L3519–3572`). |
| `L3577–3906` | **`MonitoringPage()` (`/monitoring`)** | Rekonstruksi Audit Trace (`GET /governance/reconstruct/{id}`), tabel `Status Stabilitas Model (PSI Metrics)`, tabel `OBSERVED VS INCREMENTAL` (`Campaign measurement`), serta tabel `Aktivitas terbaru` (audit events + pipeline runs). |
| `L3908–4670` | **`ModelPredictionReviewPage()` (`/models`)** | Unggah manifest JSON + records JSONL, daftar run, panel `USAGE PERMISSION` (`canDecideUsage` khusus `admin`, L4417–4483), tautkan Golden ID (`linkPredictionIdentity`), tabel baris prediksi dengan `readReasonDisplay` (spec A9, L4549–4573), serta form tinjauan independen (`reviewRun`). |
| `L4672–4997` | `CampaignBuilder()`, `LoadingScreen()`, `LoginScreen()`, `StatusBadge()` | Modal pembuatan draf kampanye (`WhatsApp`/`Email`/`In-app`/`SMS` otomatis berakhiran `_sim` di L695), layar loading, layar login `/auth/login`, dan badge status kampanye. |
| *(Tidak ada)* | **Revenue Forecasting Chart & Attribution View** | **Tidak ditemukan di seluruh 4.997 baris `App.tsx`** — belum ada halaman, komponen chart proyeksi 1–3 bulan, maupun komponen atribusi last-touch. |

### 4.2 Audit Penanda "Data Contoh / Simulasi Demo" & Penanganan *Empty State*

#### A. Titik Komponen yang BELUM Memiliki Penanda Eksplisit "Data Contoh / Simulasi Demo"
1. **Dashboard — Kartu Metrik Atas & Tabel `Pelanggan terbaru` (`App.tsx:1389-1418`, `1707-1722`):**
   - Panel `Golden Snapshot` sudah memasang pill `SINTETIS — hasil generator` (`L1434`), tetapi 4 kartu metrik utama (`Pelanggan CRM`, `Pelanggan Golden`, `Keputusan NBA`, `Kampanye & Tinjauan`) serta tabel `Pelanggan terbaru` di bawah (`L1707-1722`) **tidak memiliki penanda** apakah angka agregat berasal dari data sintetis demo atau data operasional.
2. **Customer 360 — Tab `Data Sistem`, Tabel Utama & `GoldenSnapshotsPanel.tsx` (`App.tsx:2200-2454`, `GoldenSnapshotsPanel.tsx:113-223`):**
   - Penanda *"Mode Fixture Demo"* hanya muncul di tab `Fixture Demo` (`L2251-2264`, tersembunyi di Production karena `import.meta.env.DEV`), sedangkan badge `SINTETIS — hasil generator` hanya muncul di panel kanan `CustomerProfile` (`L2619`). Ketika pengguna membuka tab **`Data Sistem`** atau tabel **`Golden Snapshot`**, tidak ada banner/penanda *"Data Contoh / Simulasi Demo"* di tingkat header daftar/tabel pelanggan maupun pada `GoldenSnapshotsPanel.tsx`.
3. **Campaign Workspace — Tabel Kampanye (`App.tsx:2867-2873`, `2934-2953`):**
   - Terdapat banner umum *"Mode uji coba"*, namun penanda baris `Data contoh (non-production)` (`L2944-2948`) hanya muncul jika nama kampanye mengandung regex `/uat\s*probe/i` (`L2935`). Kampanye demo/sintetis lain (misalnya yang terhubung ke pelanggan sintetis demo100) tidak mendapat penanda `"Data Contoh / Simulasi Demo"`.
4. **Rekomendasi NBA — `DecisionPage` (`App.tsx:3350-3511`):**
   - Kartu keputusan NBA (`decision-card`) maupun modal `HUMAN OVERRIDE` **belum memiliki penanda "Data Contoh / Simulasi Demo"** saat keputusan dievaluasi atas data/skor sintetis, serta belum menampilkan `context_factors` (spec `UI_SCORE_STATES_SPEC.md` §9).
5. **Tinjau Hasil Model — Tabel Baris & Run (`App.tsx:4333-4337`):**
   - Label `SINTETIS, bukan hasil model` hanya tampil jika `selectedRun.manifest.synthetic_label === SYNTHETIC_MODEL_LABEL` (L4333) — bila manifest ekspor tidak menyertakan properti opsional tersebut persis, label sintetis tidak muncul pada panel run.

#### B. Audit *Empty State*, Hardcoded Text, & Ketidaksinkronan Kontrak UI
1. **Keberhasilan Graceful Empty States:** Sebagian besar komponen di `Dashboard`, `CustomerPage`, `MonitoringPage`, `IdentityReviewPage`, `DecisionPage`, dan `GoldenSnapshotsPanel` sudah menangani array kosong `[]` tanpa crash dengan elemen `.empty-state`.
2. **Temuan `Hardcoded` / Ketidaksesuaian Kontrak UI pada `App.tsx`:**
   - **Dashboard CLV & Churn Hardcoded (`App.tsx:1471-1475`):** Kartu `Nilai pelanggan (CLV) & Churn` di-hardcode statis (`<b className="profile-stat-muted">Nilai pelanggan: belum dihitung</b>` dan `<span>Risiko churn: Belum dihitung</span>`) — tidak membaca nilai CLV/band dari API meskipun nanti skor sudah disetujui!
   - **Ketidakcocokan Teks Kosong pada NBA EV (`App.tsx:3469`):** Menulis `'belum ada'` saat `d.expectedValue === null`, padahal `UI_SCORE_STATES_SPEC.md` §4 & §8 mewajibkan kata **`Kosong`** (dan format `Rp` titik bila angka tersedia).
   - **Bug Prioritas `scoreServingStatus()` (`App.tsx:380-392`):** Memeriksa `decision.modelReviewStatus === 'pending_review'` dan `'rejected'` (L385–386) **sebelum** memeriksa `SCORE_CONTRACT_NOT_SERVING`, `SCORE_EXPIRED`, dan `SCORE_CUSTOMER_MISMATCH` (L389). Akibatnya pada `ui_score_status_check.mjs`, **4 dari 11 kondisi gagal** (skor `SCHEMA_PARTIAL` yang `pending_review` keliru dilabeli *"menunggu pemeriksaan reviewer"* padahal tidak akan pernah bisa dipakai sebelum kontrak diperbaiki).
   - **Pemuatan Data Skalabilitas & Endpoint Baru PR #105/#106:** `App.tsx:552` (`api.goldenCustomers(token, { limit: 100 })`), `App.tsx:1866`, dan `GoldenSnapshotsPanel.tsx:55` (`limit: 200`) masih memakai `GET /customers/golden` (yang memuat agregasi total lambat / rentan *timeout* >90s pada `limit=200`), belum bermigrasi ke endpoint **`GET /customers/golden/page`** dan **`GET /customers/golden/summary`** yang sudah dibuat di `api/golden_customers.py:334, 414`.
   - **Panel `TOP KODE RFM` (`App.tsx:1498-1516`, `2658-2660`):** Masih menampilkan distribusi dan kode RFM pada posisi utama meski `target_definitions.md` v1.5 §3.3 menetapkan RFM **di luar cakupan MVP**.
   - **Error Handling saat Startup `refreshWorkspace` (`App.tsx:550-558`):** `Promise.all([...])` akan menggagalkan seluruh pemuatan halaman dashboard apabila satu endpoint saja gagal (misalnya jika `/auth/me` atau `/customers/golden` mengalami error/timeout seperti temuan `FINAL_HANDOFF_JAMES` §5 butir 1–2).

---

## BAB 5: RENCANA LANGKAH PERBAIKAN BERITERASI (ORDERED BY DIFFICULTY)

Seluruh rencana perbaikan di bawah disusun secara ketat dari tingkat kesulitan & risiko arsitektur **PALING SULIT / KRITIS** hingga **PALING MUDAH**, tanpa mengeksekusi perubahan kode saat fase audit ini.

---

### 1. `[SANGAT SULIT / KRITIS 1]` Penyambungan 4 Sumber Input Non-Skor NBA (`consent`, `complaint`, `eligibility`, `product_suitability`) & Penyelesaian Alur Serving End-to-End
- **Path File Terkait:**
  - `api/models.py`
  - `migrations/versions/` *(migrasi Alembic baru pasca `0027_prediction_usage_authorization`)*
  - `api/decision_inputs.py`
  - `api/decisions.py`
  - `worker/tasks.py`
- **Nama Fungsi, Class, atau Endpoint Terkait:**
  - Tabel/Model baru (atau adapter tabel `source.*`) untuk consent K-10, tiket keluhan, profil kelayakan (`tenure`, `membership_days_remaining`, `replenishment`), dan kesesuaian produk.
  - Fungsi loader baru di `api/decision_inputs.py`: mis. `load_customer_consent_doc()`, `load_complaint_tickets()`, `load_eligibility_profile()`, `load_product_suitability()`.
  - `evaluate_customer_next_best_action()` pada `POST /decisions/next-best-actions/evaluate` (`api/decisions.py`) dan `campaign_execution()` (`worker/tasks.py`).
- **Perkiraan Nomor Baris Kode:**
  - `api/decisions.py` baris `90–104`
  - `worker/tasks.py` baris `94–125`
  - `api/decision_inputs.py` baris `69–162`
- **Rincian Tindakan Perbaikan:**
  1. Rancang migrasi skema PostgreSQL beserta *ingestion loader* dari data sumber (`consent_events.csv`, `service_cases.csv`, `membership_events.csv`, dan katalog produk) ke tabel terindeks ber-kunci `golden_customer_id`.
  2. Buat fungsi adapter di `api/decision_inputs.py` yang mengonversi data DB menjadi kontrak K-10 (`dict`), `List[ComplaintTicket]`, `EligibilityProfile`, dan `ProductSuitability` — dengan tetap mengembalikan `None` jika sumber belum di-ingest (tidak boleh mengarang nilai default seperti `tenure_days=0`).
  3. Ganti argumen `None` pada `api/decisions.py:94-100` dan `worker/tasks.py:98-123` (serta hapus hardcode `"global_consent": {"status": "UNKNOWN"}` pada `worker/tasks.py:118-122`) dengan hasil loader nyata agar `UAT-01`, `UAT-10`, dan `UAT-13` terbebas dari blokir `INPUT_SOURCE_UNAVAILABLE`.

---

### 2. `[SANGAT SULIT / KRITIS 2]` Penyediaan Tabel Empiris *Retention Factor* 12m, Pipeline Skor CLV/Propensity/Lifecycle Terpadu, & Pelengkapan Kontrak Skor Serving (`CHURN` ≠ `SCHEMA_PARTIAL`)
- **Path File Terkait:**
  - `services/data/models/business_clv.py`
  - `services/data/models/clv_projection.py`
  - `services/data/models/labels.py`
  - `services/data/segmentation/snapshot.py`
  - `api/decision_inputs.py`
  - *(Producer pipeline Moses di `services/data/models/`)*
- **Nama Fungsi, Class, atau Endpoint Terkait:**
  - `calculate_business_clv()` (`services/data/models/business_clv.py`)
  - `project_clv_actual_revenue()` (`services/data/models/clv_projection.py`)
  - `build_labels()` (`services/data/models/labels.py`)
  - `load_serving_score_row()` (`api/decision_inputs.py`)
- **Perkiraan Nomor Baris Kode:**
  - `services/data/models/business_clv.py` baris `13–62`
  - `services/data/models/clv_projection.py` baris `119–166`
  - `services/data/models/labels.py` baris `28–154`
  - `api/decision_inputs.py` baris `69–140`
- **Rincian Tindakan Perbaikan:**
  1. **(Moses)** Hitung dan versi-kan tabel **Retention Factor empiris 12 bulan per segmen lifecycle** (menjaga sel `< 30` pelanggan unik bernilai `null`), serta lengkapi data `replenishment_cycle_days` per kategori untuk mengaktifkan `SERVICE_REMINDER`.
  2. **(Moses)** Pastikan pipeline ekspor skor menghasilkan kontrak lengkap (`contract_status = "VALID"` bukan `"SCHEMA_PARTIAL"`) yang menyertakan `churn_score`, `churn_risk_band` (dari fungsi pemotong tunggal), `propensity_purchase`, `propensity_renew`, `clv_amount` (berbasis `actual_revenue`), `clv_tier`, `lifecycle_stage`, dan `reason_display` pengisian bertahap.
  3. **(James)** Perbarui `load_serving_score_row()` di `api/decision_inputs.py` apabila CLV/Propensity/Lifecycle disimpan di tabel terpisah (mis. menggabungkan *latest valid cutoff* yang sama antar tipe prediksi tanpa mencampur cutoff berbeda sesuai `D5_NBA_INPUT_CONTRACT.md` §4).

---

### 3. `[SULIT 3]` Diagnosa Galat `/auth/me` HTTP 500, *Timeout* Endpoint Golden, & Sinkronisasi Deployment Vercel Production vs Staging
- **Path File Terkait:**
  - `api/auth.py` & `api/security.py`
  - `api/golden_customers.py`
  - `api/customers.py`
  - `vercel.json` & konfigurasi project Vercel/Render
  - `web/src/api.ts` & `web/src/App.tsx`
- **Nama Fungsi, Class, atau Endpoint Terkait:**
  - `me()` (`GET /auth/me`, `api/auth.py`) & `get_current_user()` (`api/security.py`)
  - `GET /customers/golden`, `GET /customers/golden/page`, `GET /customers/golden/summary` (`api/golden_customers.py`)
  - `list_customers()` (`api/customers.py`)
  - `api.goldenCustomers()` (`web/src/api.ts`) & `refreshWorkspace()` (`web/src/App.tsx`)
- **Perkiraan Nomor Baris Kode:**
  - `api/auth.py` baris `248–252`, `api/security.py` baris `54–81`
  - `api/golden_customers.py` baris `297–450`
  - `api/customers.py` baris `62–109`, `188–195`
  - `web/src/App.tsx` baris `550–558`, `1864–1878`
- **Rincian Tindakan Perbaikan:**
  1. Reproduksi dan perbaiki penyebab `HTTP 500` pada `GET /auth/me` (lakukan inspeksi log Vercel/Render atas `get_current_user()` dan `UserResponse`, misalnya penanganan exception SQLAlchemy / serialisasi role di environment serverless `api/index.py`).
  2. Migrasikan pemanggilan `web/src/api.ts` & `web/src/App.tsx` + `GoldenSnapshotsPanel.tsx` dari `GET /customers/golden?limit=200` ke endpoint baru **`GET /customers/golden/page`** dan **`GET /customers/golden/summary`** (hasil PR #105/#106) agar tidak terjadi *timeout* > 90 detik di Staging/Production.
  3. Sinkronkan repositori & branch yang terhubung ke Vercel Production (`vteki-customer-intelligence.vercel.app`) dengan `main` tim, serta pastikan kejelasan kebijakan `exclude_synthetic` pada `api/customers.py:75-88` (Production bersih vs Staging demo100).

---

### 4. `[SULIT 4]` Ekspos API Baru: `GET /forecasts` (Wiring `projector.py`), `GET /decisions/summary`, `GET /monitoring/metrics`, & Penyelarasan Audit K-11 / Correlation Chain
- **Path File Terkait:**
  - `api/main.py`
  - `api/decisions.py`
  - `api/monitoring.py`
  - `api/audit.py`
  - *(Router baru)* `api/forecasts.py` (memanggil `services/decision/forecasting/projector.py`)
- **Nama Fungsi, Class, atau Endpoint Terkait:**
  - `project_revenue()`, `project_from_uplift()` (`services/decision/forecasting/projector.py`)
  - `list_decisions()` & endpoint baru `GET /decisions/summary` (`api/decisions.py`)
  - `dashboard()` & endpoint baru `GET /monitoring/metrics` (`api/monitoring.py`)
  - `record_audit_event()` (`api/audit.py`)
- **Perkiraan Nomor Baris Kode:**
  - `services/decision/forecasting/projector.py` baris `92–223`
  - `api/main.py` baris `148–159`
  - `api/decisions.py` baris `33–66`
  - `api/monitoring.py` baris `112–195`
- **Rincian Tindakan Perbaikan:**
  1. Buat router `api/forecasts.py` dan daftarkan di `api/main.py` untuk mengekspos **`GET /forecasts`** yang membungkus `project_revenue()` / `project_from_uplift()` (horizon 1–3 bulan), dengan perilaku *fail-closed* mengembalikan status `AWAITING_OUTCOMES` dan daftar `assumptions` eksplisit apabila data kampanye/outcome belum tersedia.
  2. Tambahkan endpoint **`GET /decisions/summary`** (di `api/decisions.py`) dan **`GET /monitoring/metrics`** (di `api/monitoring.py`) untuk menyediakan 5 metrik agregat Modul B (*Top 5 NBA Actions*, *Total Evaluated*, *Suppression Breakdown*, *Rasio `NO_ACTION` vs Active*, serta *Proyeksi EV* hanya untuk record dengan `serving_ready = true` dan `expected_value != null`).
  3. Selaraskan skema `gov.audit_event` pada `api/audit.py` dengan objek K-11 (`actor`, `action`, `entity`, `status`) serta tautkan `run_id` dan `correlation_id` lintas alur `import → review → usage → NBA` (`UAT-14`).

---

### 5. `[SEDANG 5]` Penyelesaian Integrasi UI Modul B: Halaman/Grafik Revenue Forecasting, Dashboard Metrics, `reason_display` (Spec A9), & Perbaikan `scoreServingStatus`
- **Path File Terkait:**
  - `web/src/api.ts`
  - `web/src/App.tsx`
- **Nama Fungsi, Class, atau Endpoint Terkait:**
  - `scoreServingStatus()` & `scoreAvailabilityLabel()` (`web/src/App.tsx`)
  - `Dashboard()` (`web/src/App.tsx`)
  - `DecisionPage()` (`web/src/App.tsx`)
  - `MonitoringPage()` (`web/src/App.tsx`)
  - Klien `api.*` (`web/src/api.ts`)
- **Perkiraan Nomor Baris Kode:**
  - `web/src/App.tsx` baris `364–392` (`scoreAvailabilityLabel`, `scoreServingStatus`)
  - `web/src/App.tsx` baris `1293–1518` (`Dashboard`, KPI CLV hardcoded L1471–1475, `TOP KODE RFM` L1498–1516)
  - `web/src/App.tsx` baris `3424–3511` (`DecisionPage` NBA cards, L3469 EV teks `'belum ada'`, `context_factors`)
  - `web/src/api.ts` baris `213–283`
- **Rincian Tindakan Perbaikan:**
  1. Perbarui `scoreServingStatus()` dan `scoreAvailabilityLabel()` di `web/src/App.tsx:364-392` mengikuti spesifikasi `docs/christ_business/integration/UI_SCORE_STATES_SPEC.md` §8 (mendahulukan `SCORE_CUSTOMER_MISMATCH`, `SCORE_CONTRACT_NOT_SERVING`, dan `SCORE_EXPIRED` sebelum `modelReviewStatus`) hingga `node docs/christ_business/demo/ui_score_status_check.mjs` lulus **11/11**.
  2. Pada `DecisionPage()` (`L3424-3511`): ganti `'belum ada'` pada `expectedValue === null` (L3469) menjadi **`Kosong`**, format nilai IDR non-null menjadi `Rp ...`, tampilkan panel terpisah **`Faktor konteks (aturan bisnis, bukan hasil model)`** untuk `context_factors`, serta tampilkan `reason_display` dua arah lengkap dengan penanda *"Pengaruhnya kecil terhadap skor."* (spec A9).
  3. Tambahkan metode pemanggilan `GET /forecasts`, `GET /decisions/summary`, dan `GET /monitoring/metrics` di `web/src/api.ts`, ganti statis `"Nilai pelanggan: belum dihitung"` di `Dashboard` (L1471–1475) dengan data agregat dinamis API (tetap `Kosong` bila `null`), tambahkan komponen grafik proyeksi 1–3 bulan (`Revenue Forecasting`), dan sembunyikan/tandai kartu `TOP KODE RFM` (L1498–1516, L2658–2660) sebagai non-MVP sesuai `target_definitions.md` v1.5 §3.3.

---

### 6. `[SEDANG 6]` Penyediaan Kredensial Demo Lengkap 4 Peran RBAC & Sinkronisasi Hak Akses `usage_approved` (*Separation of Duties*)
- **Path File Terkait:**
  - `api/demo_accounts.py`
  - `api/model_predictions.py`
  - `web/src/App.tsx`
  - `web/src/components/GovernancePage.tsx`
- **Nama Fungsi, Class, atau Endpoint Terkait:**
  - `DEMO_ACCOUNT_SPECS` & `provision_demo_accounts()` (`api/demo_accounts.py`)
  - `decide_prediction_usage()` (`POST /model-predictions/runs/{run_id}/usage`, `api/model_predictions.py`)
  - `canDecideUsage` (`web/src/App.tsx`) & tabel `scopes` (`web/src/components/GovernancePage.tsx`)
- **Perkiraan Nomor Baris Kode:**
  - `api/demo_accounts.py` baris `26–48`
  - `api/model_predictions.py` baris `501–507`
  - `web/src/App.tsx` baris `1120`
  - `web/src/components/GovernancePage.tsx` baris `121–128`
- **Rincian Tindakan Perbaikan:**
  1. Tambahkan spesifikasi akun demo untuk peran **`operator`** (`DEMO_OPERATOR_EMAIL`/`DEMO_OPERATOR_PASSWORD`) dan **`campaign_manager`** (`DEMO_CAMPAIGN_MANAGER_EMAIL`/`DEMO_CAMPAIGN_MANAGER_PASSWORD`) ke `DEMO_ACCOUNT_SPECS` di `api/demo_accounts.py:26-48` (tetap *env-only*, tanpa password hardcoded), lalu jalankan provisioning di Staging.
  2. Tetapkan bersama Mentor & tim apakah otorisasi `POST /model-predictions/runs/{run_id}/usage` tetap khusus `"admin"` (keputusan D2 saat ini) atau diperluas menjadi `require_roles("admin", "campaign_manager")` sesuai FRD §4.2 (`api/model_predictions.py:506`, `web/src/App.tsx:1120`, `GovernancePage.tsx:127`).

---

### 7. `[MUDAH 7]` Pelengkapan Penanda "Data Contoh / Simulasi Demo" di Seluruh Komponen UI & Resilient Fetching pada `refreshWorkspace`
- **Path File Terkait:**
  - `web/src/App.tsx`
  - `web/src/GoldenSnapshotsPanel.tsx`
- **Nama Fungsi, Class, atau Endpoint Terkait:**
  - `refreshWorkspace()` (`web/src/App.tsx`)
  - `Dashboard()` (`web/src/App.tsx`)
  - `CustomerPage()` (`web/src/App.tsx`)
  - `CampaignPage()` (`web/src/App.tsx`)
  - `DecisionPage()` (`web/src/App.tsx`)
  - `GoldenSnapshotsPanel()` (`web/src/GoldenSnapshotsPanel.tsx`)
- **Perkiraan Nomor Baris Kode:**
  - `web/src/App.tsx` baris `550–558`, `1389–1418`, `1707–1722`, `2200–2282`, `2934–2953`, `3424–3511`
  - `web/src/GoldenSnapshotsPanel.tsx` baris `113–121`
- **Rincian Tindakan Perbaikan:**
  1. Pasang lencana/banner konsisten bertuliskan **`Data Contoh / Simulasi Demo (Sintetis)`** pada header metrik & daftar pelanggan `Dashboard` (`L1389-1418`, `L1707-1722`), seluruh tab `CustomerPage` (`L2200-2282`) dan `GoldenSnapshotsPanel.tsx:113-121`, setiap baris kampanye simulasi di `CampaignPage` (`L2934-2953`, tidak hanya regex `/uat probe/i`), dan kartu `DecisionPage` (`L3424-3511`).
  2. Ganti `Promise.all` di `App.tsx:550-558` menjadi `Promise.allSettled` dengan peringatan per panel agar kegagalan salah satu endpoint (seperti error `/me` atau timeout `/golden`) tidak membuat seluruh halaman aplikasi gagal dirender.

---

### 8. `[MUDAH 8]` Eksekusi UAT Resmi 14 Skenario di Deployment Bersama & Seeding Keputusan NBA K-07 untuk Pengujian UI Staging
- **Path File Terkait:**
  - `docs/christ_business/demo/UAT_PLAN.md`
  - `docs/christ_business/demo/uat_dry_run.py`
  - *(Skrip terpisah non-produksi di Staging)*
- **Nama Fungsi, Class, atau Endpoint Terkait:**
  - Alur E2E `POST /decisions/next-best-actions/evaluate` → `dec.nba_decisions` (Kontrak K-07) → `POST /campaigns/{id}/launch`
- **Perkiraan Nomor Baris Kode:**
  - `docs/christ_business/demo/UAT_PLAN.md` baris `51–132`
- **Rincian Tindakan Perbaikan:**
  1. Setelah perbaikan #1–#7 di atas selesai dan terdeploy pada Staging (`https://vteki-customer-intelligence-three.vercel.app/`), lakukan pengujian manual lewat browser biasa menggunakan 4 akun peran demo (`admin`, `analyst`, `operator`, `campaign_manager`) serta jalankan ulang 14 skenario pada `UAT_PLAN.md` oleh penguji independen (bukan pembuat kode).
  2. Lampirkan bukti tangkapan layar 3 keadaan skor UI, `decision_id`, `correlation_id` terintegrasi, dan tanda tangan Mentor pada `UAT_PLAN.md` serta `FINAL_HANDOFF_CHRIST.md`.

---

*Laporan audit ini disusun murni berdasarkan fakta kode sumber, skema migrasi, kontrak JSON, serta dokumentasi repositori per 7 Desember 2026 tanpa mengubah berkas kode aplikasi apa pun.*
