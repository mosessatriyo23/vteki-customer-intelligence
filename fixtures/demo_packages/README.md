# SINTETIS — paket demo 100 CRM untuk James

**NOT APPROVED. Offline demo/review only; bukan data pelanggan riil, bukan izin outreach, import produksi, atau serving.** Tidak ada DB write dalam delivery ini. Data kontak dihasilkan generator; format nomor/domain terlihat realistis dan tidak dijamin tidak bertepatan dengan kontak sungguhan. Jangan hubungi alamat/nomor di dalam paket.

## Unduh sekarang

- [Download ZIP dari delivery branch](https://github.com/mosessatriyo23/vteki-customer-intelligence/raw/refs/heads/chore/deliver-synthetic-demo100/fixtures/demo_packages/SINTETIS-demo100-20261203.zip)
- [Checksum SHA-256](https://github.com/mosessatriyo23/vteki-customer-intelligence/blob/chore/deliver-synthetic-demo100/fixtures/demo_packages/SINTETIS-demo100-20261203.zip.sha256)
- Artefak repo: `fixtures/demo_packages/SINTETIS-demo100-20261203.zip` (204.034 byte).
- SHA-256: `c88fb8ee48b001bf2d20eaefdeb413e85650f0b14308f716f5f36c5be1b6449d`.

Link branch memerlukan akses repo bila private dan dapat berubah jika branch diubah; checksum di atas mengikat byte delivery ini. Tidak ada release/tag. ZIP menjaga byte CSV/JSON dari konversi Git CRLF. Jangan edit/re-save CSV sebelum verifikasi.

Ini adalah **artefak aktual PR #92**, bukan hanya script reproduksi atau path temp lokal. Sumber sintetis `inbound/2026-09-06` berasal dari `generator/generate.py` (`vteki-synthetic-data`, seed `20260906`, schema `2.0.0`). Parent manifest SHA-256 `5c0b0a953440031f042d1e2ee0d9f06407b03daf682bc31d8f42098a08ea6665` cocok dengan provenance manifest subset. Export ulang 100 CRM dari sumber lokal menghasilkan 11 file paket byte-identik. Tidak ada sumber pelanggan riil yang ditambahkan; pemeriksaan pola secret pada 20 file tidak menemukan kecocokan.

**Cutoff asli, bukan tanggal kini:** `2026-09-06T23:59:59+07:00` inklusif, RFM 365 hari. First 100 CRM dalam urutan file, bukan sampel representatif/100 true customers. Hasil fresh resolver 100 clusters; 100 profile + 100 segmen, masing-masing **100 PROVISIONAL, 0 APPROVED**, 0 review pairs. Tidak adanya review pair bukan bukti akurasi/approval. Snapshot retrospektif bukan jaminan point-in-time correctness atau consent outreach.

## Isi ZIP: tepat 20 file relatif root

```text
package/app_events.csv
package/branches.csv
package/catalogue_items.csv
package/consent_events.csv
package/crm_customers.csv
package/customer_visits.csv
package/generation_manifest.json
package/membership_events.csv
package/service_cases.csv
package/transaction_items.csv
package/transactions.csv
resolution/decisions.csv
resolution/mapping.csv
resolution/oversized_blocks.json
resolution/resolution_manifest.json
resolution/review_queue.csv
profiles.csv
segments.csv
validation.json
evidence.json
```

10 CSV sumber + manifest = 11 file `package/`; 5 file resolver; 4 file lainnya. Bukan arsip seluruh direktori inbound/temp. Tidak ada ground truth, `.env`, DB, kredensial, atau kode service. `evidence.json` memuat SHA-256 19 file lainnya; dirinya diikat checksum ZIP. Manifest subset memuat checksum dan counts seluruh 10 CSV. Hash manifest subset: `f23e574ce9f3ba82bc36b301014897dfe9806bb4148d3d34cb37cb993db751ef`.

| CSV sumber | Baris tanpa header |
|---|---:|
| branches | 20 |
| catalogue_items | 160 |
| crm_customers | 100 |
| transactions | 803 |
| transaction_items | 2.045 |
| app_events | 131 |
| service_cases | 4 |
| consent_events | 400 |
| membership_events | 123 |
| customer_visits | 375 |

## Ekstraksi dan validasi offline (PowerShell, root repo)

Gunakan dependency lokal repo yang sudah terpasang. Pilih direktori baru; jangan timpa output. Hentikan setiap native command bila exit nonzero. Tidak perlu `.env`, DB URL, production network, atau credentials. Validator memakai SQLite scratch lokal, **bukan DB import**; jangan tambahkan `--sqlite-staging`.

```powershell
$zip = 'fixtures/demo_packages/SINTETIS-demo100-20261203.zip'
$expected = 'c88fb8ee48b001bf2d20eaefdeb413e85650f0b14308f716f5f36c5be1b6449d'
if ((Get-FileHash $zip -Algorithm SHA256).Hash.ToLower() -ne $expected) { throw 'ZIP checksum mismatch' }
$out = Join-Path $env:TEMP ('SINTETIS-demo100-' + [guid]::NewGuid())
Expand-Archive -LiteralPath $zip -DestinationPath $out
$evidence = Get-Content "$out/evidence.json" -Raw | ConvertFrom-Json
foreach ($entry in $evidence.sha256.PSObject.Properties) {
    if ((Get-FileHash (Join-Path $out $entry.Name) -Algorithm SHA256).Hash.ToLower() -ne $entry.Value) {
        throw "Artifact checksum mismatch: $($entry.Name)"
    }
}
.venv/Scripts/python.exe -m services.data.ingestion.cli --inbound "$out/package" --report "$out/revalidated.json"
if ($LASTEXITCODE -ne 0) { throw 'Validator failed' }
```

Diharapkan `valid=true`, schema `2.0.0`, errors `{}`, rejections `[]`, counts sesuai tabel. Laporan baru mempunyai hash `0669f3745404ba0f356f2a1d16ba280fb274c29a1ab11e7dddfc9ff8e2d3391d` pada kode saat delivery.

Untuk replay output, gunakan direktori **baru**, bukan menimpa resolver/snapshot yang dikirim:

```powershell
.venv/Scripts/python.exe -m services.data.identity.cli --source "$out/package/crm_customers.csv" --synthetic-aliases --output-dir "$out/replayed-resolution"
if ($LASTEXITCODE -ne 0) { throw 'Resolver failed' }
.venv/Scripts/python.exe -m services.data.customer360.cli --inbound "$out/package" --resolution "$out/replayed-resolution" --cutoff-at 2026-09-06T23:59:59+07:00 --output "$out/replayed-profiles.csv"
if ($LASTEXITCODE -ne 0) { throw 'Profile failed' }
.venv/Scripts/python.exe -m services.data.segmentation.cli --inbound "$out/package" --resolution "$out/replayed-resolution" --cutoff-at 2026-09-06T23:59:59+07:00 --window-days 365 --output "$out/replayed-segments.csv"
if ($LASTEXITCODE -ne 0) { throw 'Segmentation failed' }
```

Hash output delivery/replay:

| File | SHA-256 |
|---|---|
| profiles.csv | `01cb5e585d2c0c548e7322565d7891d4e4e74b4650159b3fa66e65f79e3b37f6` |
| segments.csv | `a00c5456921eae998a0be2fad74e1a05dfa0d6374dbe6851e050a072cb08be81` |
| resolution/mapping.csv | `98ee8de9abd4affb0543ebbbdb26c0559ecda330df9adceb010e509fd72b4dca` |
| resolution/resolution_manifest.json | `6f1e821f19de39b806f6fc313e15fadaef4d78f779cc4796a31af2745e9cfd1d` |

Delivery diverifikasi dengan ekstraksi baru: 20/20 file byte-identik, semua 19 evidence hashes cocok, validator sukses, replay resolver/profile/segmen menghasilkan hash identik. Exporter tests: 7 passed. Tidak ada acceptance PostgreSQL/UI atau approval governance; jangan klaim sudah diterima James.

## Upload browser `/dev/demo-upload` (paket `SINTETIS-demo100-20261205.zip`)

Endpoint admin-only ini menulis raw/source/identity/snapshot, yang **tidak** boleh dilakukan role runtime API (`scripts/runtime_roles.sql`). Grant runtime tidak diperluas. Endpoint memakai engine terpisah dari `VTEKI_DEMO_INGEST_DATABASE_URL` (login demo writer); bila tidak diset, respons `503` dan DB runtime tidak disentuh untuk import (auth admin tetap via `DATABASE_URL` biasa).

**Wajib: database sama, role berbeda.** `/dev/scores/runs` membaca lewat `DATABASE_URL` biasa, jadi `VTEKI_DEMO_INGEST_DATABASE_URL` harus menunjuk ke database **yang sama** yang dibaca app (database demo terisolasi), hanya dengan login writer berhak tulis. URL ke database lain membuat import sukses namun skor tidak melihat datanya. Jangan pernah arahkan ke produksi. Retry `ingest` yang `ALREADY_DONE` memverifikasi payload raw tersimpan sama dengan baris CSV pinned; selisih → `409`.

Boundary import/persistence dan keterbatasan lengkap: [handoff](../../docs/moses_data_ai/SYNTHETIC_DATA_PACKAGE_HANDOFF_2026-12-03.md). Tidak ada perubahan API/worker/services pada delivery ini.
