# Runbook Presentasi — Staging Demo V-TEKI (Iterasi 5)

Target: `https://vteki-customer-intelligence-three.vercel.app/`
Status dokumen: **disusun dari sandbox pengembangan. Verifikasi langsung ke PostgreSQL staging dan
browser live BELUM dilakukan oleh penyusun.** Bagian "Status" di bawah mencatat apa yang
terbukti dan apa yang belum.

## 1. Status 4 tugas kritis presentasi

| # | Tugas | Yang sudah terbukti (sandbox) | Yang BELUM terbukti | Status |
|---|---|---|---|---|
| 1 | Model approved → `SCORE_READY`, angka NBA/EV tampil | Tes end-to-end SQLite: seed SoD (analyst ajukan, admin tinjau, `usage_approved = True`) lalu `run_nba_evaluation` menghasilkan `SCORE_READY`, `serving_ready = true`, EV angka, `is_simulated = true` (`tests/decision/test_deploy_staging_seed.py`). | Di staging PostgreSQL: pelanggan aplikasi harus terpetakan ke Golden **APPROVED** (lihat blokir B1 & B2). | **BLOKIR** |
| 2 | Badge "Data Contoh / Simulasi Demo" di Customer 360, Decision Cards, Dashboard | Badge berbasis data di: header Dashboard, profil Customer 360 (`activeGolden.is_simulated`), kartu keputusan NBA (`rationale.is_simulated`), panel ringkasan keputusan, panel monitoring. Build dan `tsc` lulus. | Tampilan visual di browser live belum diperiksa. Badge di profil Customer 360 bergantung pada `is_simulated` Golden, yang di-true-kan oleh gerbang `VTEKI_ALLOW_SYNTHETIC_DEMO` di deployment. | **Terimplementasi, belum diverifikasi live** |
| 3 | UAT 14 skenario PASS dengan SoD independen | `uat_dry_run.py`: **14/14 PASS**, exit 0 (lihat `UAT_HASIL_DRY_RUN.md`). | **Penguji independen tidak ada.** UAT ini dijalankan otomatis oleh penyusun kode, sehingga TIDAK memenuhi syarat SoD. UAT resmi di lingkungan bersama harus dijalankan manusia lain (lihat §5). | **PASS otomatis; UAT independen BELUM** |
| 4 | Grafik Revenue Forecasting dengan label ASSUMPTION_ONLY | Komponen `RevenueForecastChart` di Dashboard membaca `GET /forecasts`. Grafik hanya menampilkan kerangka bulan +1..+3 berlabel "Kosong", badge "ASSUMPTION_ONLY" dan "Data Contoh / Simulasi Demo". Tidak ada angka karangan. | Proyeksi berangka belum ada: endpoint mengembalikan `AWAITING_OUTCOMES` sampai ada hasil pengukuran kampanye nyata. | **Terimplementasi (status, bukan angka)** |

## 2. Blokir yang membutuhkan keputusan

- **B1 — Panjang `customer_code`.** `core.customers.customer_code` berukuran 32 karakter, sedangkan
  ID CRM pada paket demo100 adalah UUID 36 karakter. Pemetaan identitas yang pasti (syarat
  `PUT /customers/{id}/golden-identity`) tidak bisa dibuat tanpa memperpanjang kolom.
  *Opsi:* (a) migrasi Alembic baru yang memperbesar `customer_code` ke 64 — membutuhkan persetujuan
  karena menyentuh skema; atau (b) memakai kode sumber yang lebih pendek yang sudah terpetakan.
- **B2 — Status identitas Golden di staging `PROVISIONAL`.** Seed SoD dan NBA hanya menargetkan
  identitas `APPROVED` (keputusan tata kelola). Menyetujui identitas demo100 adalah keputusan
  governance Moses/Christ, bukan keputusan teknis, dan tidak dilakukan oleh skrip ini.
- **B3 — Akses staging.** Sandbox penyusun tidak punya akses ke PostgreSQL staging dan tidak
  bisa login ke aplikasi live. Langkah §4 harus dijalankan oleh operator yang memiliki akses.

## 3. Deploy seed staging (`scripts/deploy_staging_seed.py`)

Kredensial **tidak pernah** ditulis di kode. Set sebagai environment variable (secret store
Vercel/Render), jangan di berkas apa pun di repositori:

```
DATABASE_URL=postgresql+psycopg://...        # staging, bukan produksi
MIGRATION_DATABASE_URL=postgresql+psycopg://...
VTEKI_ALLOW_SYNTHETIC_DEMO=true
DEMO100_ADMIN_PASSWORD=...                   # >= 12 karakter, bukan placeholder
DEMO100_ANALYST_PASSWORD=...
DEMO100_OPERATOR_PASSWORD=...
DEMO100_CAMPAIGN_PASSWORD=...
```

```
python scripts/deploy_staging_seed.py --dry-run   # periksa prasyarat, tanpa perubahan
python scripts/deploy_staging_seed.py             # alembic upgrade head + seed
```

Kode keluar: `0` sukses penuh; `2` prasyarat gagal (tidak ada perubahan); `3` sebagian
(akun/model tersimpan, keputusan NBA belum bisa dibuat karena B1/B2).

Skrip menolak lingkungan produksi (`APP_ENV`/`VERCEL_ENV=production`), menolak non-PostgreSQL,
dan tidak mencetak kredensial.

## 4. Checklist verifikasi live (dijalankan operator, bukan penyusun)

1. Buka `https://vteki-customer-intelligence-three.vercel.app/` di jendela **Incognito**.
   Halaman login harus tampil tanpa layar kosong dan tanpa error di konsol.
2. Login dengan masing-masing dari 4 akun demo. Peran yang tampil harus sesuai.
3. Dashboard: badge "Data Contoh / Simulasi Demo" di header; panel proyeksi menampilkan
   `AWAITING_OUTCOMES`; kartu CLV/Churn menampilkan "Belum tersedia" atau angka nyata.
4. Customer 360: badge simulasi di samping nama pelanggan dan di ringkasan Golden.
5. Rekomendasi NBA: kartu dengan badge simulasi; EV angka hanya untuk status `SCORE_READY`.
6. Monitoring: panel "Metrik keputusan NBA" dan badge simulasi tampil.
7. Tab jaringan (Network): tidak ada respons 404 atau CORS pada `/decisions/summary`,
   `/monitoring/metrics`, `/forecasts`, `/customers/golden`.
8. Matikan satu endpoint (mis. blokir `/forecasts` di devtools) dan muat ulang: halaman inti
   tetap tampil dengan pesan "Sebagian data belum dapat dimuat".

## 5. UAT independen (syarat SoD)

Penguji HARUS orang yang tidak menulis kode fitur ini, dan dicatat namanya beserta tanggal.
Jalankan 14 skenario dari `UAT_PLAN.md` terhadap staging live, lampirkan tangkapan layar,
`decision_id`, dan `correlation_id`. Hasil UAT otomatis di `UAT_HASIL_DRY_RUN.md` **tidak**
menggantikan UAT ini.

## 6. Keamanan (wajib sebelum commit)

- **Kata sandi uji yang sudah bocor:** kata sandi admin `BAff5QIB...` tertulis di dokumen audit
  `audit_kesiapan_dan_perbaikan_v1.md`. Jangan menyimpan dokumen itu di `docs/` tanpa
  menghapus kata sandi, dan **rotasi** kata sandi akun `admin.demo100` di staging.
- `.gitignore` sekarang mengabaikan `.env.*` (kecuali `.env.example`), `*.p12`, `*.pfx`, dan
  folder `secrets/`.
- Repositori ini bukan clone git di sandbox, sehingga `git ls-files` **belum** dijalankan.
  Jalankan `git ls-files | grep -E '\.env|\.pem|\.key|secret'` di mesin operator sebelum push.
  Jika ada hasil yang tidak seharusnya, gunakan `git rm --cached <berkas>` lalu tambahkan ke
  `.gitignore`. Jangan menghapus berkas lokal.
