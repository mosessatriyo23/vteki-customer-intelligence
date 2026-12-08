# Business UAT Checklist — VTEKI Customer Intelligence

**Status UAT Formal:** `MENUNGGU PELAKSANAAN TESTER INDEPENDEN (MANUSIA)`  
**Tanggal Disiapkan:** 2026-12-08  
**Dasar Commit (`origin/main`):** `01e80bac47770070ad9527156d519500d496becf`

> **PENTING:** Dokumen ini adalah checklist UAT bisnis formal yang harus dijalankan oleh **penguji independen (bukan developer/penulis fitur yang sedang diuji)** pada lingkungan staging/demo bersama. Keberhasilan unit test atau `uat_dry_run.py` di sandbox lokal **tidak** menggantikan UAT bisnis formal dan tidak boleh diklaim sebagai UAT lulus.

## Prasyarat Pelaksanaan UAT

1. Lingkungan staging/demo terpisah dari Production (`APP_ENV != production`), dengan database migrasi `0028_expand_customer_code` aktif.
2. Akun demo 4 peran telah dibuat melalui mekanisme resmi `python -m api.demo_accounts` (tanpa password hardcoded di dokumen; kredensial didistribusikan lewat kanal aman terpisah):
   - `admin.demo100@example.com` (`admin`)
   - `analyst.demo100@example.com` (`analyst` — pengunggah/author)
   - Akun `analyst` kedua untuk penguji review independen (Separation of Duties)
   - `operator.demo100@example.com` (`operator`)
   - `campaign.demo100@example.com` (`campaign_manager`)
3. Seluruh data uji diberi label jelas sebagai **Data Contoh / Simulasi Demo** (`SINTETIS-*`).
4. Tidak ada modifikasi UI/font atau bypass RBAC selama pengujian.

## Identitas Penguji & Lingkungan

| Field | Diisi Saat Pelaksanaan |
| --- | --- |
| Nama Penguji Independen | _(Belum diisi)_ |
| Peran / Unit Bisnis Penguji | _(Belum diisi)_ |
| Tanggal & Waktu Pelaksanaan (WIB) | _(Belum diisi)_ |
| URL / Environment Target | _(Belum diisi)_ |
| Commit SHA yang Diuji | _(Belum diisi)_ |

---

## Skenario UAT Bisnis

### 1. Customer 360 & Golden Customer

| ID | Skenario | Peran | Langkah Pengujian | Expected Result | Actual Result | Status (`PASS`/`FAIL`/`BLOCKED`) | Bukti (Correlation ID / Screenshot) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| **BUAT-01** | Daftar & Detail Golden Customer 360 | `operator` / `analyst` | Buka daftar Golden Customer (`/customers/golden/page`), filter `source_batch_id` & `identity_status`, buka detail & provenance. | Data berasal dari DB (bukan preview palsu); menampilkan cutoff, transaksi, retained revenue, visits, renewal, lifecycle, RFM, dan status pemetaan (`MAPPED_CRM`/`MAPPED_SOURCE`/`UNLINKED`). CLV & churn tetap kosong bila tidak ada skor approved. | _(Menunggu eksekusi)_ | `PENDING` | |
| **BUAT-02** | Konsistensi Pencarian, Pagination & CSV Export | `analyst` | Jalankan filter `identity_status` (termasuk `REVIEW_REQUIRED`) pada `/customers/golden/page` lalu unduh CSV dari `/customers/golden/export` dengan filter sama. | Jumlah baris dan nilai pada CSV identik dengan hasil database/halaman; tidak ada eksekusi formula Excel (`=`, `+`, `-`, `@`). | _(Menunggu eksekusi)_ | `PENDING` | |

### 2. Identity Resolution & Manual Review

| ID | Skenario | Peran | Langkah Pengujian | Expected Result | Actual Result | Status (`PASS`/`FAIL`/`BLOCKED`) | Bukti |
| --- | --- | --- | --- | --- | --- | --- | --- |
| **BUAT-03** | Antrean & Keputusan Identity Review | `operator` -> `analyst` | `operator` mendaftarkan kandidat review (`POST /identity-reviews`), lalu `analyst` memutuskan `keep_separate` atau `merge` (`POST /identity-reviews/{id}/decision`). | Status berubah `pending` -> `resolved`, reviewer & waktu tercatat, audit event `identity.review_queued` dan `identity.review_decided` tersimpan. Tidak ada auto-merge tanpa keputusan. | _(Menunggu eksekusi)_ | `PENDING` | |
| **BUAT-04** | Proteksi Tautan Golden Identity | `admin` | Coba tautkan pelanggan ke Golden ID yang masih `PROVISIONAL` atau source code tidak cocok (`PUT /customers/{id}/golden-identity`). | API menolak dengan `409 Conflict`; hanya Golden ID berstatus `APPROVED` dengan exact source match yang diterima. | _(Menunggu eksekusi)_ | `PENDING` | |

### 3. Model Review & Usage Approval (Governance)

| ID | Skenario | Peran | Langkah Pengujian | Expected Result | Actual Result | Status (`PASS`/`FAIL`/`BLOCKED`) | Bukti |
| --- | --- | --- | --- | --- | --- | --- | --- |
| **BUAT-05** | Impor Artefak & Separation of Duties (SoD) | `analyst` (author) | Impor `contract_manifest.json` + `records.jsonl` sintetis, lalu coba review run milik sendiri. | Impor berhasil (`201`, status `pending_review`, `serving_ready: false`); percobaan self-review ditolak (`409 Conflict`). | _(Menunggu eksekusi)_ | `PENDING` | |
| **BUAT-06** | Independent Review Tidak Mengaktifkan Serving | `analyst` (reviewer ke-2) | Reviewer kedua melakukan review (`reviewed` dengan catatan alasan). Evaluasi NBA sebelum usage approval. | Status menjadi `reviewed`, `usage_approved` tetap `null`/`false`; evaluasi NBA tetap memblokir skor (`SCORE_PRESENT_NOT_APPROVED`, `MODEL_USAGE_NOT_APPROVED`, `NO_ACTION`). | _(Menunggu eksekusi)_ | `PENDING` | |
| **BUAT-07** | Usage Approval & Revocation oleh Admin | `analyst` (uji 403) -> `admin` | `analyst` mencoba approve usage -> harus `403`. `admin` menyetujui usage (`approved: true`) lalu mencabutnya (`approved: false`). | Non-admin ditolak `403`; setelah `admin` approve, skor menjadi `SCORE_READY`; setelah dicabut, evaluasi NBA berikutnya kembali memblokir skor (`MODEL_USAGE_NOT_APPROVED`). | _(Menunggu eksekusi)_ | `PENDING` | |

### 4. NBA Recommendation & Personalized Nudge

| ID | Skenario | Peran | Langkah Pengujian | Expected Result | Actual Result | Status (`PASS`/`FAIL`/`BLOCKED`) | Bukti |
| --- | --- | --- | --- | --- | --- | --- | --- |
| **BUAT-08** | Fail-Closed Tanpa Consent / Data Lengkap | `analyst` | Evaluasi NBA untuk pelanggan yang belum memiliki consent aktif atau katalog/eligibility tidak tersambung. | API mengembalikan `NO_ACTION`, `serving_ready: false`, `expected_value: null`, dan daftar `unavailable_sources` yang jujur. | _(Menunggu eksekusi)_ | `PENDING` | |
| **BUAT-09** | Rekomendasi Valid & Human Override | `analyst` -> `operator` | Evaluasi NBA pada pelanggan demo dengan skor approved + sumber tersambung, lalu `operator` melakukan override dengan alasan. | Rekomendasi aktif + Expected Value IDR tampil dengan flag simulasi; override mengubah status ke `overridden` dan tercatat di audit trail. | _(Menunggu eksekusi)_ | `PENDING` | |

### 5. Campaign Approval, Simulator & Measurement

| ID | Skenario | Peran | Langkah Pengujian | Expected Result | Actual Result | Status (`PASS`/`FAIL`/`BLOCKED`) | Bukti |
| --- | --- | --- | --- | --- | --- | --- | --- |
| **BUAT-10** | Alur Approval Campaign & Tolak Launch Tanpa Approval | `campaign_manager` | Buat draft campaign, coba launch langsung -> harus `409`. Ajukan approval (`PendingApproval`), coba launch -> harus `409`. Approve lalu Launch. | Launch hanya berhasil setelah `Approved` (`200`), status menjadi `Active`, job worker masuk antrean dengan `channel_simulator: true`. | _(Menunggu eksekusi)_ | `PENDING` | |
| **BUAT-11** | Eksekusi Simulator Worker & Holdout Guardrail | `campaign_manager` / `operator` | Jalankan worker (`python -m worker --once`), periksa hasil job dan measurement. | `external_delivery: false`, `control_exposure_count: 0`, tidak ada pesan eksternal terkirim; measurement awal berstatus `AWAITING_OUTCOMES` tanpa angka uplfit karangan. | _(Menunggu eksekusi)_ | `PENDING` | |

### 6. Revenue Forecasting, Monitoring & Audit Trail

| ID | Skenario | Peran | Langkah Pengujian | Expected Result | Actual Result | Status (`PASS`/`FAIL`/`BLOCKED`) | Bukti |
| --- | --- | --- | --- | --- | --- | --- | --- |
| **BUAT-12** | Revenue Forecasting Jujur (Awaiting -> Computed) | `analyst` | Panggil `GET /forecasts` sebelum ada pengukuran `COMPUTED`, lalu setelah pengukuran `COMPUTED` + riwayat transaksi tersedia. | Sebelum pengukuran: `status: AWAITING_OUTCOMES`, `scenarios: null`. Setelah pengukuran + baseline transaksi: `status: COMPUTED_SCENARIOS`, `label: ASSUMPTION_ONLY`, skenario `conservative`/`base`/`optimistic`, daftar asumsi, sumber data, dan `is_simulated` tampil akurat. | _(Menunggu eksekusi)_ | `PENDING` | |
| **BUAT-13** | Monitoring Dashboard & Drift | `analyst` / `admin` | Periksa `GET /monitoring/dashboard` dan `GET /monitoring/metrics`. | Menampilkan data aktual dari DB (drift, measurements, pipeline runs, ringkasan NBA); tidak menampilkan status model aktif bila belum ada run `usage_approved`. | _(Menunggu eksekusi)_ | `PENDING` | |
| **BUAT-14** | Rekonstruksi Audit & RBAC Negatif | `admin` & `operator` | Uji akses endpoint admin (`/admin/health`, `/audit/events`) dengan role non-admin, lalu jalankan `GET /governance/reconstruct/{correlation_id}` sebagai `admin`. | Non-admin ditolak `403`; tidak ada kebocoran secret/password di respons/log; rekonstruksi mengembalikan jejak event dan decision trace lengkap. | _(Menunggu eksekusi)_ | `PENDING` | |

---

## Ringkasan Sign-Off UAT Bisnis

- **Total Skenario:** 14 (`BUAT-01` s.d. `BUAT-14`)
- **Status Saat Ini:** `0 PASS / 0 FAIL / 14 PENDING` (menunggu pelaksanaan penguji independen manusia).
- **Catatan:** Bukti dry-run otomatis sandbox tersedia di `docs/christ_business/demo/UAT_HASIL_DRY_RUN.md` (14/14 PASS pada SQLite sandbox) dan `tests/test_e2e_demo_flow.py`, namun **bukan** pengganti sign-off UAT bisnis manusia.

| Peran | Nama | Keputusan | Tanggal |
| --- | --- | --- | --- |
| Penguji Bisnis Independen | _(Menunggu)_ | _(Menunggu)_ | |
| Pemilik Produk / Mentor | _(Menunggu)_ | _(Menunggu)_ | |
