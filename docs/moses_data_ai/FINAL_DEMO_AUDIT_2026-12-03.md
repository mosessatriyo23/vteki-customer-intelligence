# Audit akhir kesiapan demo Jumat — 3 Desember 2026

**Sifat:** audit baca-saja atas `main` pada commit `16ea963` (sama dengan `origin/main` saat diperiksa). Tidak ada perubahan DB, tidak ada posting ke GitHub, tidak ada commit/push. **Bukan penandatanganan UAT, bukan persetujuan model/identitas/serving.** Tidak ada persentase kelengkapan.

Pemeriksaan jaringan (baca saja): daftar run CI GitHub, `GET /api/health` produksi, hash ZIP lokal. Tidak ada kredensial atau ID internal yang dicatat di sini.

## Matriks bukti

| Area | Status | Bukti / path | Catatan |
|---|---|---|---|
| CI `main` | **Terverifikasi** | 5 run `VTEKI CI` terakhir pada `main` semuanya `success`, termasuk commit `16ea963` | Hanya CI; bukan bukti deploy. |
| Kesehatan produksi | **Terverifikasi (sesaat)** | `GET /api/health` → 200, `status ok`, `database ok` | Tidak terbukti bahwa produksi menjalankan `16ea963`; API deployments GitHub kosong. **Pending:** cek commit yang dideploy di dasbor Vercel. |
| ZIP PR #94 | **Terverifikasi** | `fixtures/demo_packages/SINTETIS-demo100-20261203.zip` (204.034 byte) + `.sha256` + `README.md`; hash lokal cocok dengan handoff | Ada di `main` (git-tracked). Isi: 10 CSV + manifest, 100 CRM; tanpa ground truth/DB/kredensial. |
| Hasil offline paket 100 | **Terverifikasi oleh handoff, belum diulang di audit ini** | `docs/moses_data_ai/SYNTHETIC_DATA_PACKAGE_HANDOFF_2026-12-03.md`: validator valid, 100 baris CRM sumber, 100 cluster hasil resolver dan 100 profil/segmen, **100 PROVISIONAL, 0 APPROVED**; jumlah pelanggan sebenarnya tidak dibuktikan | Pemilihan = 100 baris CRM pertama, bukan sampel representatif. |
| Readback DB-isolated (PostgreSQL) | **PENDING** | Handoff §3 langkah 6 dan "PostgreSQL ... tidak dijalankan" | Belum ada bukti readback: counts/checksum sumber, cakupan mapping, kesetaraan key profil+segmen, replay, rollback konflik. Hanya SQLite contract tests. |
| Dasbor "fixture-sample" | **Terverifikasi (kode)** | `api/customers.py` (`/customers/fixture-sample`, baca `fixtures/intg_v1/crm_customers.csv`, maks 100), `web/src/api.ts`, `web/src/App.tsx` (`mapFixtureCustomer`, `isFixtureSample`), `vercel.json` (`includeFiles`) | `ltv`, `churn_risk`, `next_best_action` selalu `null`, Golden ID `null`. Ini daftar CRM statis, **bukan** hasil model/Golden. |
| Panel Golden | **Terverifikasi (kode), isi produksi tidak diaudit** | `web/src/GoldenSnapshotsPanel.tsx` memanggil `/customers/golden?limit=200`; status `PROVISIONAL` ditampilkan "SEMENTARA" | Isi bergantung data di DB. Paket 100 **belum** terbukti terpublikasi ke DB (lihat readback). |
| Churn nyata | **Terverifikasi sebagai artefak dev offline; bukan siap serving** | `docs/moses_data_ai/CHURN_MODEL_AUDIT_2026-12-03.md`, `MODEL_CARD_FITTED_CHURN_DEV_1_0.md` | Semua 50.640 baris `SCHEMA_PARTIAL`, `serving_ready=false`, tanpa `prediction_id`/`valid_until`/CLV/kalibrasi. `artifacts/` di-gitignore, jadi dokumen tidak bisa diverifikasi ulang dari repo. Tidak ada registry/promosi/izin pakai untuk model ini. |
| UAT produksi 2 Des | **Terverifikasi sebagian** | `docs/uat-evidence/2026-12-02-capstone-vteki/UAT_14_REPORT.md` + 01–07 JSON | Laporan sendiri: 13 PASS, UAT-14 **PARTIAL_BLOCKED**, "bukan 14/14". Skor yang diuji adalah `SINTETIS-A/B/C`, bukan churn nyata. |
| Rencana UAT Christ | **Pending (rencana)** | `docs/christ_business/demo/UAT_PLAN.md`: semua "Hasil aktual" masih `BELUM DIJALANKAN`; penandatangan `[ISI]` | Dry run sandbox `UAT_HASIL_DRY_RUN.md` tidak menggantikan UAT resmi. UAT_PLAN tertanggal 26 Nov dan belum disinkronkan dengan laporan 2 Des. |
| UAT ditandatangani | **TIDAK ADA** | Tidak ada berkas tanda tangan penguji independen | Audit ini tidak menyatakan UAT signed. |

## Cara membedakan dua sumber di UI

1. **Profil Pelanggan 360 (daftar CRM)** bersifat fixture-first dengan fallback DB: App memanggil endpoint fixture dan pelanggan DB, lalu memakai fixture jika tersedia; bila gagal/kosong dapat memakai pelanggan DB. Untuk baris dengan `isFixtureSample=true`, sumbernya `fixtures/intg_v1/crm_customers.csv`: nilai belum dihitung, churn/rekomendasi/Golden ID kosong, kunci CRM Customer ID dan tanpa provenance. Pastikan sumber runtime sebelum menjelaskan screenshot; kode wiring saja tidak membuktikan sumber baris yang tampil.
2. **Panel "Golden Customer Snapshot"** memakai data DB lewat API. Ciri: kolom Golden ID, cutoff, retained revenue, lifecycle, lencana status identitas. `SEMENTARA` = PROVISIONAL, `DISETUJUI` = APPROVED. Tombol "Lihat" provenance hanya untuk peran yang berhak.
3. **Bahaya salah baca:** fixture tersedia hingga 100 baris sintetis; paket Golden menghasilkan 100 baris offline, tetapi jumlah runtime panel DB belum terverifikasi. Jangan menyebut daftar CRM sebagai hasil Golden/model. **Saran perbaikan UI (tidak dikerjakan):** label eksplisit "Sampel fixture CRM, bukan Golden" di halaman Profil. Kode saat ini tidak punya label itu. Teksnya masih "profil ... langsung dari sistem".
4. Jika runtime sudah memastikan mode fixture, ucapkan: "daftar ini dari berkas CRM sintetis". Jika memakai fallback DB, sebut sumber DB. Untuk panel Golden, hanya nyatakan jumlah dan status SEMENTARA sesuai hasil read-back yang benar-benar ditampilkan.

## Pemeriksaan freeze

- `git status` awal: bersih. CR-INTG-001 dan audit ini disusun Moses pada sesi yang sama dan diajukan dalam satu PR dokumentasi.
- `HEAD` = `origin/main` = `16ea963`; tidak ada PR terbuka.
- **Rekomendasi freeze:** catat commit `16ea963` sebagai commit demo. Perubahan lanjutan hanya dokumen, kecuali ada blocker.
- Sebelum demo, ulangi: `git status`, `git rev-parse HEAD` vs `origin/main`, run CI terbaru, `GET /api/health`, hash ZIP vs `.sha256`.

## Blocker segera dan pemilik

| # | Blocker | Pemilik | Aksi minimal |
|---|---|---|---|
| 1 | Readback PostgreSQL terisolasi paket 100 belum ada | James (bukti), Moses (paket) | Jalankan preflight dan publish di DB terisolasi berizin, simpan bukti counts/checksum/key equality. Tanpa ini jangan klaim Golden 100 tampil dari paket. |
| 2 | Churn nyata tidak bisa dipakai NBA | Moses (kontrak producer), Christ/admin (izin pakai) | Demo harus menyebut "dev, SCHEMA_PARTIAL, belum serving". Jangan mengisi `usage_approved` atau kolom kontrak agar hijau. |
| 3 | Worker persisten produksi (UAT-14) diblokir | James | Beri keputusan: demo worker lokal atau tunda. Jelaskan terbuka. |
| 4 | UAT resmi belum ada penguji/penandatangan | Christ (koordinasi UAT), penguji independen dan mentor yang berwenang (bukan Moses selaku penulis model) | Tunjuk penguji bukan pembuat kode; isi "Hasil aktual" hanya dari bukti nyata. |
| 5 | Label sumber di UI Profil ambigu | Christ/James (UI) | Opsional sebelum freeze; kalau tidak, andalkan narasi di atas. |
| 6 | Versi yang dideploy belum dikonfirmasi | James | Cocokkan deployment Vercel dengan `16ea963`. |
| 7 | CR-INTG-001 (`docs/moses_data_ai/CR-INTG-001_MOSES_BASELINE_REQUEST.md`) disusun Moses dan diajukan bersama audit ini; manifest beku tidak diubah | Christ, mentor | Putuskan cakupan K-01–K-05, representasi K-12, dan persetujuan tertulis. Status implementasi tetap PROPOSED. Pengguna kemudian melaporkan mentor menyetujui dalam mentoring; rincian lingkup dan referensi tertulis belum dicatat. Ini tidak menutup bukti DB/UI/UAT. |

## Batas audit

Tidak dijalankan: pytest, UI/browser, PostgreSQL, validator ZIP ulang. Hanya hash ZIP, wiring kode, CI, dan health yang diperiksa langsung. Isi panel Golden di produksi dan commit yang dideploy tidak diverifikasi.
