# Penutupan audit runtime Moses dan tugas James

## Status dan lingkup

Audit langsung pada https://vteki-customer-intelligence.vercel.app, sesi 3 Desember 2026. Sumber kode origin/main `23290cf`, CI success; commit deployment belum dicocokkan lewat dashboard Vercel. Login tiga akun demo berhasil melalui API; browser headless diperiksa dengan role author. Tidak ada import, approval, evaluate NBA, launch kampanye, perubahan konfigurasi atau DB langsung. Login dan GET dapat menghasilkan audit event aplikasi.

Ini penutupan inventaris/bukti sisi Moses, **bukan** sign-off UAT atau penerimaan produksi. Tidak ada kredensial, token, respons mentah atau mapping pelanggan di dokumen ini. Akun demo yang passwordnya dibagikan di chat perlu dirotasi melalui pemilik platform.

## Observasi langsung

| Bagian | Observasi | Makna/batas |
|---|---|---|
| Login | Tiga akun HTTP200 | Bukan bukti reviewer manusia independen |
| Data Sistem | GET /customers?limit=200: 200, 0 baris | Jalur terfilter; bukan bukti tabel fisik kosong |
| Golden | GET /customers/golden?limit=200: 200, 0 baris pada tiga akun | Tidak ada snapshot yang disajikan pada query itu; DB target/isi perlu diperiksa James |
| Fixture | GET /customers/fixture-sample?limit=100: 200, 100 item | Browser menjelaskan fixture legacy, bukan publish paket schema-v2 |
| Identity review | Admin: 200, 0 antrean; author: 403 | Pembatasan role bukan bug tanpa bukti kontrak berbeda |
| NBA | 19 keputusan, semua recommended_action NO_ACTION | selected_action null bukan action utama; UI menyebut skor/input protektif tidak tersedia |
| Model | 2 run reviewed, usage_approved false, masing-masing 2 record CONTRACT_COMPLIANT, producer SINTETIS-producer-1 | Run demo lama; bukan churn fitted atau subset79. Skema compliant tidak berarti serving diizinkan |
| Kampanye | 1 kampanye, status Active, email_sim | Belum membuktikan job/worker selesai |
| Monitoring | drift0, campaign_measurements0, pipeline_runs0; audit20 pada respons | Bukan total seluruh audit database |
| Browser author | Customer360, kampanye, NBA, model dirender; tidak tertangkap console/page error atau respons API >=400 saat navigasi yang diuji | Bukan seluruh role/aksi/UAT; perlu menunggu request selesai |
| Loading | Model sempat 0 sebelum menjadi2; Customer360 kemudian memilih fixture | Pisahkan loading/empty/error agar nol sementara tidak dibaca sebagai kehilangan data |

## Deliverable Moses yang sudah tersedia

1. Paket sumber existing generator: `fixtures/demo_packages/SINTETIS-demo100-20261203.zip`, SHA256 `c88fb8ee48b001bf2d20eaefdeb413e85650f0b14308f716f5f36c5be1b6449d`.
2. Acuan exact: `GENERATOR_DEMO100_COMPARISON.md` dan `scripts/verify_demo100_reference.py`. Full-field comparison hanya ekspor PostgreSQL; API limited-field diperiksa terpisah.
3. Target paket pada isolated database yang sesuai: 100 profil dan100 segmen PROVISIONAL; 803 transaksi mentah,761 qualifying profile transactions; retained revenue1267334972 (bukan CLV); visits375; renewals41. Angka ini bukan observasi produksi.
4. Runner existing `scripts/run_synthetic_isolated_publish.py` dengan guard explicit PostgreSQL kosong/akses eksklusif. Bukan loader produksi; stage commits terpisah. PG CI sudah lulus sebelumnya.
5. Subset model existing: `fixtures/demo_packages/SINTETIS-churn-review79-20261203.zip`, SHA256 `3543376b077837ecc2091ef97c3314af24330e2ed425e9258ecd52a654c65b91`. 79 record development SCHEMA_PARTIAL; quota nonrepresentatif, bukan metrik populasi. Manifest+records harus berasal dari ZIP sama.
6. `CHURN_REVIEW_PACKAGE_TRANSFER.md`: provenance/ukuran/checksum dan batas import. Subset lulus pure validator, belum runtime import. Golden UUID model full-registry tidak dijamin ada/matching demo100. Jangan meremapnya demi import.
7. Adapter consent/complaint dan kalkulator replenishment tersedia; wiring API/worker dan keputusan semantik bisnis tidak ditutup oleh keberadaan adapter.

## Tugas minimal James, berurutan

### P0: satu jalur data → API → web yang nyata

- Konfirmasi target DB API dan commit deployment secara tersanitasi. Periksa apakah isolated DB hasil uji sebelumnya masih tersedia/berisi data.
- Gunakan staging/local yang terhubung DB isolated itu; jangan ingest ulang target nonkosong atau bypass runner.
- Jika harus menjalankan ulang pengujian, gunakan DB disposable baru dimigrasi dan explicit factory, bukan DATABASE_URL production.
- Readback sumber, mapping, snapshots, batch/cutoff/status dan nilai terhadap acuan Moses.
- GET Golden harus menyajikan hasil yang sama; projection nama harus berasal mapping sah. Verifikasi Customer360 dan ringkasan di browser. Jangan pakai fixture sebagai bukti publish.
- Ringkasan harus mengungkap cakupan/limit; bukan total DB bila dibatasi200. Loading bukan empty.
- Jika API punya data tetapi UI kosong: cek target URL, auth/role, response mapping, filter, network/console. Jika API kosong: telusuri DB target/publish dahulu, bukan membuat pelanggan baru.

### P1: review model, NBA, kampanye

- Coba subset79 hanya di target berizin yang memenuhi prasyarat; simpan hasil import/readback atau blocker spesifik. Jangan memasangkan manifest induk atau mengubah UUID/status agar lolos.
- NBA masih memasukkan consent_doc, complaint_tickets, eligibility dan product_suitability None pada kode yang diperiksa. Integrasikan sumber yang terverifikasi melalui jalur existing dan aturan Christ; absence tetap fail-closed.
- Targeting memerlukan mapping/approval sah; tampilnya PROVISIONAL bukan izin targeting. Jangan membuat dummy agar dropdown penuh.
- Periksa job/worker kampanye simulated dan hasil measurement; Active tidak sama dengan selesai. Jangan menghubungi kontak generator.
- Tambahkan regresi kasus source_batch_id berisi null (%00) yang pernah memicu500 pada8260587. CI terbaru success tidak membuktikan kasus itu sudah diperbaiki.

### Production tetap menunggu izin

Sebelum perubahan: backup/recovery dan cakupannya, konflik batch/mapping, daftar tabel/operasi, jalur resmi untuk DB nonkosong, grants minimum, batas transaksi/retry/rollback serta rencana readback. Backup/restore yang memerlukan operasi baru harus diotorisasi terpisah. Tidak ada izin production dalam dokumen ini.

## Checklist penerimaan James

- [ ] Target DB dan build aplikasi cocok, tanpa membagikan connection string.
- [ ] Hasil PostgreSQL cocok acuan paket dan mapping provenance.
- [ ] API Golden menyajikan data; nilai dan status cocok DB.
- [ ] Customer360 menampilkan nama sumber yang sah, status/cutoff/batch dan metrik.
- [ ] Ringkasan cocok API dengan cakupan jelas.
- [ ] Browser/network/console diverifikasi pada URL dan commit tertentu.
- [ ] Import model dibuktikan atau blocker dicatat; bukan menaikkan status.
- [ ] NBA/kampanye dilaporkan terpisah sesuai input dan worker yang tersedia.
- [ ] Tidak ada perubahan production tanpa otorisasi spesifik.

Kirim satu laporan singkat: commit/URL/DB target tersanitasi, hasil aktual vs acuan, screenshot tanpa PII, tes/regresi/CI, blocker dan pemilik. Jangan menandai semuanya selesai berdasarkan screenshot fixture atau CI saja.
