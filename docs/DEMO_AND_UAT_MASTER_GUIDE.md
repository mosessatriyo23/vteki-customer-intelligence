# VTEKI Customer Intelligence — Panduan Resmi Demo & Business UAT (Dokumen Terpusat)

**Status Dokumen:** Sumber Utama Resmi (Single Source of Truth) untuk Demo & Business UAT  
**Tanggal Pembaruan:** 8 Desember 2026  
**Branch Revisi:** `marvin/revision-integration` (disinkronkan dengan `origin/main` `01e80ba`)  
**Status Business UAT Independen (Manusia):** `NOT VERIFIED` (menunggu pelaksanaan oleh penguji independen yang bukan pembuat kode)

> **Catatan Konsolidasi:** Repositori ini memiliki ~115 dokumen historis dari sprint pengembangan sebelumnya. Dokumen-dokumen lama tersebut **tidak dihapus** demi jejak audit, tetapi seluruh pelaksanaan demo dan Business UAT resmi kini mengacu pada dokumen ini.

---

## 1. Tujuan Demo & Lingkungan

Demo ini bertujuan memverifikasi alur bisnis end-to-end **VTEKI Customer Intelligence** secara transparan dan sesuai prinsip governance:

1. Data pelanggan dan identitas berasal dari database dengan label jelas (**Data Contoh / Simulasi Demo** pada lingkungan demo/staging; bukan data produksi fiktif).
2. Model AI tidak otomatis aktif — harus melalui **Model Development → Model Review (oleh pihak lain / SoD) → Admin Usage Approval → Business Output**.
3. Seluruh output bisnis (Churn, CLV, Propensity, NBA, Personalized Nudge, Campaign Simulator, Attribution, Revenue Forecasting, Monitoring, dan Audit) bersifat **fail-closed** bila prasyarat belum terpenuhi.

### Lingkungan yang Digunakan

- **Demo / Staging Terisolasi:** PostgreSQL terpisah (`APP_ENV != production`), Alembic head `0028_expand_customer_code`, dan gerbang demo eksplisit `VTEKI_DEMO_SYNTHETIC_FEED=true`.
- **Produksi:** Tidak diubah dalam revisi ini (`APP_ENV=production` mengunci gerbang feed sintetis secara otomatis).
- **Catatan Data CRM (`crm_customers(5).csv`):** File `crm_customers(5).csv` **tidak ditemukan** di workspace repositori saat audit (`fixtures/intg_v1/crm_customers.csv` adalah satu-satunya file CRM fixture yang tersedia). Tidak ada pembuatan data customer fiktif baru maupun penulisan ke database Production.

---

## 2. Setup & Prasyarat

1. Salin `.env.example` ke `.env` dan isi `POSTGRES_PASSWORD`, `BOOTSTRAP_ADMIN_PASSWORD`, `JWT_SECRET`, serta variabel password 4 peran demo dengan nilai kuat (minimal 12 karakter). **Jangan commit `.env`.**
2. Jalankan stack lokal:
   ```powershell
   docker compose --env-file .env up --build -d
   docker compose exec api python -m api.bootstrap
   ```
3. Siapkan 4 akun demo resmi (idempoten, tanpa menyentuh Production):
   ```powershell
   docker compose exec api python -m api.demo_accounts
   ```
4. (Opsional lingkungan demo/staging terisolasi) Seed data demo berlabel **Data Contoh / Simulasi Demo**:
   ```powershell
   docker compose exec api python scripts/seed_demo_approved_model.py
   ```
5. Jalankan worker untuk eksekusi campaign simulator & import:
   ```powershell
   docker compose exec worker python -m worker --once
   ```

---

## 3. Tabel Akun Demo Resmi & Akses Role

> **Keamanan:** Tidak ada password plaintext di repositori atau dokumen ini. Evaluator/penguji memperoleh password melalui variabel environment `.env` / secret manager staging atau saluran komunikasi terpisah dari mentor/admin staging (`scripts/deploy_staging_seed.py` & `api/demo_accounts.py`).

| Role | Email Resmi Demo | Variabel Password | Status Verifikasi Login | Hak Akses & Batasan Utama |
| --- | --- | --- | --- | --- |
| `admin` | `admin.demo100@example.com` | `$DEMO_ADMIN_PASSWORD` | **TERVERIFIKASI** (API test `test_demo_accounts.py` PASS; live staging perlu konfirmasi ulang saat demo) | Semua menu, manajemen user, tautan Golden ID, Usage Approval/Revocation model, audit trail & rekonstruksi. |
| `analyst` | `analyst.demo100@example.com` | `$DEMO_ANALYST_PASSWORD` | **TERVERIFIKASI** (API test `test_demo_accounts.py` PASS) | Executive Dashboard, Customer 360, Golden Provenance, Impor & Review Model (diblokir `409` bila mereview run sendiri; diblokir `403` untuk Usage Approval), Evaluasi NBA, Forecasting, Monitoring. |
| `operator` | `operator.demo100@example.com` | `$DEMO_OPERATOR_PASSWORD` | **TERVERIFIKASI** (API test `test_demo_accounts.py` PASS) | Customer 360, antrean Identity Review, Human Override NBA, pencatatan drift. Diblokir `403` pada manajemen user, Usage Approval, dan audit admin. |
| `campaign_manager` | `campaign.demo100@example.com` | `$DEMO_CAMPAIGN_MANAGER_PASSWORD` | **TERVERIFIKASI** (API test `test_demo_accounts.py` PASS) | Campaign Workspace (`Draft → PendingApproval → Approved → Active` simulator), melihat Customer 360 & Monitoring. Diblokir `403` pada Usage Approval & admin endpoints. |

### Klarifikasi Akun Lain yang Pernah Tercatat

- `e2e-admin@example.com`, `e2e-analyst@example.com`, `e2e-operator@example.com`, `e2e-campaign@example.com`: **bukan akun demo aktif**; hanya dipakai sementara pada skrip test otomatis.
- `admin@example.com`: akun bootstrap awal dari `python -m api.bootstrap` (`$BOOTSTRAP_ADMIN_EMAIL` / `$BOOTSTRAP_ADMIN_PASSWORD`), bukan bagian dari 4 peran demo terpisah.
- Untuk menguji **Separation of Duties (SoD)** pada Model Review, gunakan **dua akun berbeda** (mis. `analyst.demo100@example.com` mengunggah run, lalu `admin.demo100@example.com` atau akun `analyst` kedua meninjau run tersebut).

---

## 4. Urutan Flow Demo End-to-End

```text
1. Login & RBAC (4 peran)
2. Customer 360 (label Data Contoh, sumber customer360.profile_snapshots, status identitas, cutoff)
3. Identity Resolution & Manual Review (antrean review, keputusan merge/keep_separate, tanpa auto-merge)
4. Model Review (Tinjau Hasil Model: unggah manifest + records, SoD tolak self-review 409)
5. Approval (Admin Usage Approval: non-admin ditolak 403; admin setujui / cabut izin pakai)
6. Model Output (Churn, CLV, Propensity hanya tampil setelah disetujui)
7. Recommendation / NBA & Personalized Nudge (EV IDR atau NO_ACTION fail-closed + template aman)
8. Campaign Management & Experimentation (Draft -> PendingApproval -> Approved -> Active simulator + holdout 10%)
9. Conversion & Revenue Attribution (AWAITING_OUTCOMES -> COMPUTED tanpa angka palsu)
10. Revenue Forecasting (GET /forecasts + RevenueForecastPanel: baseline vs conservative/base/optimistic, ASSUMPTION_ONLY)
11. Monitoring, Consent & Audit Trail (dashboard, drift, fail-closed consent, rekonstruksi correlation_id)
```

---

## 5. Business UAT — 10 Skenario Uji Berurutan (UI + Alur Bisnis)

**Ketentuan:** Wajib dijalankan oleh **penguji independen (bukan pembuat kode)**. Status saat ini adalah **`NOT VERIFIED`** untuk pengujian manusia independen (uji otomatis developer tercatat terpisah di bagian 6).

| ID | Nama Skenario | Role Tester | Prasyarat | Langkah Uji | Hasil yang Diharapkan | Hasil Aktual | Status | Bukti / Screenshot | Catatan Blocker |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| **UAT-B01** | Login & Verifikasi Akses Berbasis Role | Semua 4 peran (`admin`, `analyst`, `operator`, `campaign_manager`) | Akun demo telah di-provision via `api.demo_accounts`. | Login bergantian dengan 4 peran; periksa menu navigasi dan coba akses aksi di luar izin (mis. `analyst` membuka `/admin/health` atau menyetujui izin pakai model). | Login berhasil untuk 4 peran; menu sesuai role; akses tidak berwenang ditolak API (`403`) dan UI menampilkan pesan akses ditolak. | _(Menunggu penguji independen)_ | `NOT VERIFIED` | | Membutuhkan tester independen di staging. |
| **UAT-B02** | Customer 360: Label Data Contoh, Sumber & Status | `operator` / `analyst` | Snapshot Golden Customer demo tersedia di DB. | Buka halaman Customer 360 / Golden Customer; periksa badge **Data Contoh**, sumber tabel (`customer360.profile_snapshots`), status identitas (`PROVISIONAL`/`APPROVED`), cutoff, filter, dan ekspor CSV (`/customers/golden/export`). | Label **Data Contoh** tampil bila mode simulasi; CLV/churn tetap "Belum tersedia" bila belum ada skor approved; CSV konsisten dengan filter halaman. | _(Menunggu penguji independen)_ | `NOT VERIFIED` | | File `crm_customers(5).csv` tidak tersedia di repo; menggunakan data demo berlabel. |
| **UAT-B03** | Identity Resolution & Review Identitas | `operator` → `analyst` | Ada kandidat duplikat atau buat antrean via UI/API. | `operator` membuat/memeriksa antrean review identitas; `analyst` memutuskan `keep_separate` atau `merge` dengan catatan. | Status berubah `pending → resolved`, reviewer & waktu tercatat, tidak ada auto-merge tanpa keputusan manusia, audit tercatat. | _(Menunggu penguji independen)_ | `NOT VERIFIED` | | Menunggu tester independen. |
| **UAT-B04** | Tinjau Hasil Model & Empty State | `analyst` | Buka menu **Tinjau Hasil Model**. | Periksa layar saat kosong maupun setelah ada run; verifikasi status `pending_review` / `reviewed` / `rejected` dan banner `DEVELOPMENT · NON-SERVING`. | Tidak ada layar kosong tanpa penjelasan; empty state menampilkan langkah berikutnya yang jelas; status governance tampil akurat. | _(Menunggu penguji independen)_ | `NOT VERIFIED` | | Menunggu tester independen. |
| **UAT-B05** | Review Model oleh Pihak Berbeda (SoD) | `analyst` (author) → reviewer ke-2 | Run model telah diunggah oleh `analyst`. | Author mencoba mereview run sendiri → harus gagal (`409`). Reviewer berbeda meninjau run dan memberi catatan review. | Self-review ditolak (`409`); review oleh orang kedua mengubah status ke `reviewed` namun `usage_approved` tetap belum aktif. | _(Menunggu penguji independen)_ | `NOT VERIFIED` | | Membutuhkan 2 akun berbeda saat UAT. |
| **UAT-B06** | Usage Approval & Pencabutan oleh Admin | `analyst` → `admin` | Run berstatus `reviewed` oleh pihak berbeda dari author. | `analyst` mencoba memberi izin pakai → ditolak (`403`). `admin` menyetujui izin pakai (`approved: true`), lalu uji pencabutan (`approved: false`). | Hanya `admin` yang dapat menyetujui/mencabut izin pakai; pencabutan langsung memblokir skor pada evaluasi NBA berikutnya. | _(Menunggu penguji independen)_ | `NOT VERIFIED` | | Persetujuan model produksi nyata tetap memerlukan keputusan manusia. |
| **UAT-B07** | Verifikasi Hasil Churn, CLV & Propensity | `analyst` | Run sintetis yang sah telah disetujui (`usage_approved = true`) dan ditautkan ke Golden ID `APPROVED`. | Periksa skor churn, CLV, dan propensity pada detail model & ringkasan dashboard sebelum vs sesudah approval. | Sebelum approval: tampil "Belum tersedia" / kosong. Setelah approval sah: skor tampil beserta label simulasi/provenance. | _(Menunggu penguji independen)_ | `NOT VERIFIED` | | Model produksi nyata Moses masih `SCHEMA_PARTIAL` (dev-only). |
| **UAT-B08** | Next-Best-Action & Personalized Nudge | `analyst` → `operator` | Pelanggan demo memiliki Golden ID `APPROVED`, skor approved, consent aktif, dan katalog aktif. | Jalankan evaluasi NBA pada pelanggan lengkap vs pelanggan tanpa consent; periksa alasan, EV (IDR), template nudge, dan uji human override oleh `operator`. | Pelanggan lengkap menghasilkan aksi + EV IDR + alasan transparan; pelanggan tanpa consent menghasilkan `NO_ACTION` (fail-closed); override tercatat di audit. | _(Menunggu penguji independen)_ | `NOT VERIFIED` | | Parameter EV (`REVENUE_FACTOR_BY_ACTION`, `INCENTIVE_COST_RULES`) masih `PROVISIONAL`. |
| **UAT-B09** | Campaign, Experimentation, Attribution & Revenue Forecasting | `campaign_manager` → `analyst` | Rekomendasi NBA aktif tersedia. | Buat campaign Draft → Request Approval → Approve → Launch (simulator worker); periksa holdout 10%, `external_delivery=false`, measurement (`AWAITING_OUTCOMES` → `COMPUTED`), lalu buka grafik **Proyeksi Pendapatan 1–3 Bulan**. | Launch sebelum approval ditolak (`409`); worker hanya menjalankan simulator; setelah measurement `COMPUTED` + riwayat transaksi tersedia, `RevenueForecastPanel` menampilkan skenario `Konservatif`/`Basis`/`Optimistis`, asumsi, dan sumber data. | _(Menunggu penguji independen)_ | `NOT VERIFIED` | | Worker persisten tidak tersedia di Vercel Serverless; gunakan host worker/Docker. |
| **UAT-B10** | Monitoring, Consent & Audit Trail | `admin` / `analyst` | Alur UAT-B01 s.d. UAT-B09 telah dijalankan. | Buka Monitoring Dashboard & Audit Trail; jalankan rekonstruksi dengan `correlation_id`; verifikasi consent fail-closed dan tidak ada kebocoran secret. | Dashboard menampilkan metrik aktual dari DB; audit trail merekonstruksi urutan event & decision trace; tidak ada secret di UI/API/log. | _(Menunggu penguji independen)_ | `NOT VERIFIED` | | Menunggu tester independen. |

---

## 6. Bukti Pengujian Otomatis Developer (Bukan Pengganti UAT Independen)

- `ruff check .` — PASS
- `black --check .` — PASS
- `mypy services api worker --ignore-missing-imports` — PASS
- `web`: `npm ci && npm run build` (`tsc -b && vite build`) — PASS
- `pytest` (unit, integration, RBAC, Golden CSV export, Forecasting API, Model Review lifecycle, 4-role demo accounts, E2E demo flow smoke test) — PASS pada SQLite terisolasi
- `docs/christ_business/demo/uat_dry_run.py` (`VTEKI_DEMO_SYNTHETIC_FEED=true`) — 14/14 PASS pada sandbox SQLite lokal

---

## 7. Open Business Decisions & Blocker

| Topik | Status | Modul Terdampak | Keterangan & Keputusan yang Dibutuhkan |
| --- | --- | --- | --- |
| **Churn Window (90 vs 180 hari)** | **DIPUTUSKAN MENTOR (90 hari)** — opsional konfirmasi tertulis dosen | Churn Prediction, Labeling, Monitoring | Dikonfirmasi Mentor 29 Nov & disetujui 3 Des 2026: churn prediction horizon = **90 hari WIB** (`FINAL_HANDOFF_CHRIST.md` §3). Angka 180 hari hanya untuk batas kedaluwarsa membership segmen `CHURNED`. |
| **Definisi `WIN_BACK`** | **DIPUTUSKAN MENTOR (Bab 1 `DORMANT` 181–365 hari)** | Segmentation, NBA Eligibility | Dikonfirmasi Mentor 30 Nov 2026 (`target_definitions.md` §F), dikunci oleh `tests/decision/test_bab4_conformance.py`. |
| **Parameter Expected Value (EV)** | **OPEN BUSINESS DECISION (`PROVISIONAL`)** | NBA EV Calculator, Ranking Aksi | `REVENUE_FACTOR_BY_ACTION` dan `INCENTIVE_COST_RULES` di `services/decision/nba/ev_calculator.py` masih placeholder `PROVISIONAL`; butuh pengesahan angka resmi dari pemilik bisnis. |
| **Peta Kategori Bersebelahan (`ADJACENT_CATEGORIES`)** | **OPEN BUSINESS DECISION (`PROVISIONAL`)** | Product Suitability, `CROSS_SELL` | Peta di `api/decision_inputs.py` masih `PROVISIONAL`; butuh konfirmasi kategori produk bisnis. |
| **Asumsi Peluruhan Forecast (`effect_decay_per_month`)** | **OPEN BUSINESS DECISION** | Revenue Forecasting | Nilai decay skenario (0.8 / 0.9 / 1.0) adalah asumsi skenario (`ASSUMPTION_ONLY`), bukan fakta terukur. |
| **Personalized Nudge: Template vs LLM** | **TERVERIFIKASI (Template Sesuai Governance)** | Personalized Nudge | Dokumentasi (`REASON_CODE_EVIDENCE_DESIGN_2026-11-17.md`) menetapkan pesan tampilan hanya boleh dari template lokal terverifikasi dengan fact-package whitelist agar bebas halusinasi/PII. Brief tidak mewajibkan LLM; template dipertahankan. |

---

## 8. Troubleshooting Empty States

- **Tinjau Hasil Model kosong:** Unggah `contract_manifest.json` + `records.jsonl` sebagai `analyst`/`admin`, lalu tinjau dengan akun berbeda dan setujui izin pakai sebagai `admin`.
- **NBA / CLV / Churn tampil "Kosong" atau `NO_ACTION`:** Periksa (1) apakah Golden Customer berstatus `APPROVED` dengan exact source mapping, (2) apakah run model sudah `reviewed` oleh pihak berbeda DAN `usage_approved = true` oleh `admin`, (3) apakah kontrak skor lengkap (`CONTRACT_COMPLIANT`) dan belum kedaluwarsa 30 hari, dan (4) apakah consent & sumber eligibility/catalogue tersambung.
- **Proyeksi Pendapatan tampil `AWAITING_OUTCOMES` / `INSUFFICIENT_BASELINE_DATA`:** Jalankan minimal satu kampanye simulator hingga tercatat di `act.campaign_contact_history`, catat pengukuran `COMPUTED` di Monitoring, dan pastikan `source.transactions` memiliki minimal 1 bulan riwayat transaksi `COMPLETED`/`PARTIAL_REFUND`.

---

## 9. Dokumen Pendukung Terkait

- Laporan Final & Handoff: [`docs/FINAL_REPORT_VTEKI_2026-12-08.md`](FINAL_REPORT_VTEKI_2026-12-08.md)
- Checklist Eksekusi UAT Bisnis: [`docs/BUSINESS_UAT_CHECKLIST.md`](BUSINESS_UAT_CHECKLIST.md)
- Panduan 4 Peran Demo: [`docs/christ_business/reference/PANDUAN_DEMO_4_PERAN.md`](christ_business/reference/PANDUAN_DEMO_4_PERAN.md)
- Definisi Target & Keputusan Bisnis: [`docs/christ_business/approved/target_definitions.md`](christ_business/approved/target_definitions.md)
- Handoff Decisioning (Christ): [`docs/christ_business/approved/FINAL_HANDOFF_CHRIST.md`](christ_business/approved/FINAL_HANDOFF_CHRIST.md)
- Handoff Data & AI (Moses): [`docs/moses_data_ai/FINAL_HANDOFF_MOSES.md`](moses_data_ai/FINAL_HANDOFF_MOSES.md)
- Handoff Platform (James): [`docs/james_platform/FINAL_HANDOFF_JAMES_2026-12-04.md`](james_platform/FINAL_HANDOFF_JAMES_2026-12-04.md)
- Panduan Deployment: [`docs/DEPLOYMENT_VERCEL_RENDER_NEON.md`](DEPLOYMENT_VERCEL_RENDER_NEON.md)
