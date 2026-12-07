# Panduan Demo 4 Peran — V-TEKI Customer Intelligence

Dokumen ini tidak memuat password. Nilai ada di environment variable (lihat bagian 1).

## 1. Lokasi kredensial demo

| Akun | Email (default) | Variabel password |
|---|---|---|
| admin | `admin.demo100@example.com` | `$DEMO_ADMIN_PASSWORD` |
| analyst | `analyst.demo100@example.com` | `$DEMO_ANALYST_PASSWORD` |
| operator | `operator.demo100@example.com` | `$DEMO_OPERATOR_PASSWORD` |
| campaign_manager | `campaign.demo100@example.com` | `$DEMO_CAMPAIGN_MANAGER_PASSWORD` |

Tempat penyimpanan:
- `api/demo_accounts.py`: definisi empat akun, nama variabel, dan pemisahan tugas.
- `.env.example`: nilai demo untuk penyiapan lokal dan staging.
- `scripts/deploy_staging_seed.py`: pemanggilan penyiapan akun saat deploy staging.
- `docs/christ_business/reference/DRAF_EMAIL_MENTOR.md`: draf email untuk mentor (kirim terpisah dari repositori).

Salin `.env.example` ke `.env`, lalu jangan commit `.env`.

## 2. Penyiapan

1. `docker compose --env-file .env up --build -d`
2. `python -m api.demo_accounts` (idempoten; akun yang sudah ada dilewati)
3. Jalankan `python scripts/seed_demo_approved_model.py` untuk data demo, identitas CR-DEMO-01, dan run model sintetis.

Semua data demo diberi label **Data Contoh / Simulasi Demo**.

## 3. Alur pengujian per peran

Format: akun → menu → aksi → hasil yang diharapkan

**Admin** (`admin.demo100`)
1. Login → Governance → Review model Moses → pilih run berstatus `reviewed` → Izin pakai `Setujui` → hasil: `usage_approved = true`, audit `model.prediction_run.usage_approved`.
2. Pengguna → lihat daftar empat akun → hasil: role sesuai tabel.
3. Audit trail → filter per correlation ID → hasil: jejak event tersedia.

**Analyst** (`analyst.demo100`)
1. Login → Executive Dashboard → hasil: angka agregat dari `/decisions/summary`, badge simulasi tampil.
2. Review model Moses → Impor artefak → hasil: run berstatus `pending_review`.
3. Forecasting → hasil: proyeksi 1–3 bulan, atau status `AWAITING_OUTCOMES` bila belum ada pengukuran.
4. Pengujian SoD: coba tinjau run yang diimpor sendiri → hasil: ditolak (409). Coba setujui izin pakai → hasil: ditolak (403).

**Operator** (`operator.demo100`)
1. Login → Customer 360 → pilih pelanggan dengan Golden ID → hasil: provenance identitas status `APPROVED` (CR-DEMO-01), badge simulasi tampil.
2. NBA → Evaluasi pelanggan → hasil: kartu rekomendasi, Expected Value dalam IDR, atau `NO_ACTION` dengan alasan bila kebijakan memblokir.
3. Override → pilih aksi dan isi alasan → hasil: keputusan berstatus `overridden`, tercatat di audit.

**Campaign Manager** (`campaign.demo100`)
1. Login → Campaign Workspace → Buat draf → hasil: status `Draft`.
2. Hitung audiens → hasil: jumlah audiens dan pembagian treatment/holdout.
3. Request Approval → hasil: status `PendingApproval`.
4. Approve & Launch → hasil: status `Active`, pembagian 10% holdout deterministik, pengukuran tersimpan (`AWAITING_OUTCOMES` bila hasil belum ada).

## 4. Catatan batasan

Pelanggan dan identitas demo bersifat sintetis. Hasil pengukuran kampanye dan proyeksi pendapatan tidak menunjukkan dampak nyata sebelum outcome tersedia.
