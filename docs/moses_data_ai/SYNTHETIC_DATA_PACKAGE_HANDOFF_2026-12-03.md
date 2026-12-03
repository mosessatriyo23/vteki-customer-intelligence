# Paket data sintetis untuk James — 3 Desember 2026

**Status: verifikasi offline, bukan import produksi atau approval serving.** Tidak ada network, pembacaan `.env`, kredensial, perubahan fixture/ground truth, API/worker/aturan Christ, training model, commit, atau push. Pembaruan bounded menambahkan exporter offline dan tests selain dokumentasi; tidak mengubah pipeline services. PostgreSQL, UI, acceptance James dan approval governance **pending / tidak dijalankan**.

## Delivery aktual ke repo (3 Desember 2026)

Catatan status audit di atas bersifat historis: delivery berikut **menambahkan arsip dan dokumentasi untuk commit/push/PR**, bukan menjalankan import atau approval. Paket bounded aktual PR #92 sekarang tersedia di **`fixtures/demo_packages/SINTETIS-demo100-20261203.zip`** (204.034 byte), bukan hanya path temp lokal. [Download dari delivery branch](https://github.com/mosessatriyo23/vteki-customer-intelligence/raw/refs/heads/chore/deliver-synthetic-demo100/fixtures/demo_packages/SINTETIS-demo100-20261203.zip) (perlu akses repo jika private).

**SHA-256 ZIP:** `c88fb8ee48b001bf2d20eaefdeb413e85650f0b14308f716f5f36c5be1b6449d`. [README delivery](../../fixtures/demo_packages/README.md) memuat checksum, daftar tepat 20 file, instruksi ekstraksi/validator/replay, counts dan batasan. Paket berisi 11 file sumber (10 CSV + manifest), 5 resolver, profiles, segments, validation dan evidence; tanpa ground truth, `.env`, kredensial atau DB. ZIP menjaga byte asli dari konversi CRLF Git.

Verifikasi delivery: 19/19 hashes evidence cocok; parent manifest cocok dengan sumber generator sintetis; export ulang menghasilkan 11/11 file sumber byte-identik. Ekstraksi ZIP 20/20 byte-identik; validator current `valid=true`, errors `{}`, rejections `[]`; replay resolver/profile/segmen menghasilkan hashes identik. Masing-masing 100 profile/segmen tetap **100 PROVISIONAL, 0 APPROVED**. Cutoff tetap **2026-09-06**, bukan tanggal delivery. Kontak sintetis tidak boleh dihubungi (format realistis tidak menjamin tidak bertepatan dengan kontak sungguhan). Tidak ada DB write atau perubahan API/worker/services; acceptance James/produksi/governance tetap pending. Tidak diklaim sudah dikirim lewat chat/email kepada James.

## Paket demo utama: bounded 100 CRM sumber (pembaruan 3 Desember)

**Gunakan paket bounded ini untuk demo James, bukan import paket penuh di bagian audit berikut.** `scripts/prepare_synthetic_demo_package.py` mengekspor baris sumber yang sudah ada, tanpa regenerasi/DB/network. Tidak ditemukan exporter subset existing sebelum penambahan ini. Default `--customers 100`, batas 1–200; untuk permintaan demo gunakan 100–200. Output wajib belum ada, termasuk direktori kosong; input tidak ditimpa. Paket hasil hanya berisi 10 CSV dan manifest baru.

Pilihan deterministik: **100 baris CRM pertama dalam urutan file**, bukan 100 true customers dan bukan sample representatif. Branches/catalogue disalin lengkap byte-identik. Transaksi dipilih berdasarkan CRM ref (unassigned/excluded CRM dibuang); items mengikuti transaksi terpilih; app/consent/case/membership mengikuti CRM; visits harus cocok dengan CRM dan transaksi terpilih. Semua previous membership-event links tetap utuh atau validasi gagal—tidak mengubah ID/status/timestamp/amount untuk meloloskan validator. Validator memeriksa kontrak/FK/semantik hasil sebelum direktori paket diterbitkan. Source checksum diverifikasi sebelum/sesudah export; exporter tidak mengklaim full source semantic-validation baru, yang sudah diaudit di bawah.

Manifest baru menghitung ulang table hashes/counts, volumes, checksums; menyimpan `provenance.source_manifest_sha256` dan kebijakan pemilihan. Tidak mewariskan `golden_customers`, duplicate/trajectory/ground-truth metadata sebagai kebenaran subset, dan tidak menyalin file truth. First-N bisa memotong kelompok alias di sumber penuh: **identitas subset tidak boleh dianggap authoritative atau identik dengan resolusi full registry**. Nol pair review bukan bukti approval atau akurasi.

### Perintah bounded yang sudah dijalankan

PowerShell dari root repo, dependency lokal existing. Root output **`C:/Users/asus/AppData/Local/Temp/opencode/moses-demo100-20261203`**; path artefak bagian ini relatif root tersebut. Untuk ulang gunakan root baru, hentikan pada setiap exit nonzero.

```powershell
$env:TEMP = 'C:/Users/asus/AppData/Local/Temp/opencode'
$env:TMP = $env:TEMP
$out = "$env:TEMP/moses-demo100-20261203"
.venv/Scripts/python.exe -m scripts.prepare_synthetic_demo_package --customers 100 --output "$out/package"
.venv/Scripts/python.exe -m services.data.ingestion.cli --inbound "$out/package" --report "$out/validation.json"
.venv/Scripts/python.exe -m services.data.identity.cli --source "$out/package/crm_customers.csv" --synthetic-aliases --output-dir "$out/resolution"
.venv/Scripts/python.exe -m services.data.customer360.cli --inbound "$out/package" --resolution "$out/resolution" --cutoff-at 2026-09-06T23:59:59+07:00 --output "$out/profiles.csv"
.venv/Scripts/python.exe -m services.data.segmentation.cli --inbound "$out/package" --resolution "$out/resolution" --cutoff-at 2026-09-06T23:59:59+07:00 --window-days 365 --output "$out/segments.csv"
```

Exporter dan standalone validator sama-sama **valid=true**, schema `2.0.0`, errors `{}`, rejections `[]`. Volumes aktual:

| File di `package/` | Baris |
|---|---:|
| branches.csv | 20 |
| catalogue_items.csv | 160 |
| crm_customers.csv | 100 |
| transactions.csv | 803 |
| transaction_items.csv | 2.045 |
| app_events.csv | 131 |
| service_cases.csv | 4 |
| consent_events.csv | 400 |
| membership_events.csv | 123 |
| customer_visits.csv | 375 |

Resolver aktual: **100 source CRM → 100 Golden clusters**, candidate/review pairs **0**, oversized blocks **0**. Profile **100** dan segmen **100**, masing-masing **100 PROVISIONAL**, **0 REVIEW_REQUIRED**, **0 APPROVED**. Pemeriksaan key Golden+cutoff unik dan sama persis lulus; total source_identity_count=100. Jumlah true/latent subset **tidak dihitung/tidak diketahui**. Cutoff inklusif `2026-09-06T23:59:59+07:00`, RFM 365 hari, rule version tetap proposed seperti audit di bawah.

Lifecycle aktual: ACTIVE **20**, AT_RISK **4**, CHURNED **1**, DORMANT **5**, LOYAL **19**, NEVER_TRANSACTED **1**, NEW **2**, OCCASIONAL **48**; total **100**. Tidak ada REACTIVATED/UNCLASSIFIED pada run ini. Ini label rules, bukan approval bisnis.

| Artefak relatif root bounded | SHA-256 |
|---|---|
| `package/generation_manifest.json` | `f23e574ce9f3ba82bc36b301014897dfe9806bb4148d3d34cb37cb993db751ef` |
| `package/crm_customers.csv` | `92e10839241edfe60adf4084ef4fd0360deae8da9396aeac6501e6b706ad2a52` |
| `validation.json` | `0669f3745404ba0f356f2a1d16ba280fb274c29a1ab11e7dddfc9ff8e2d3391d` |
| `profiles.csv` | `01cb5e585d2c0c548e7322565d7891d4e4e74b4650159b3fa66e65f79e3b37f6` |
| `segments.csv` | `a00c5456921eae998a0be2fad74e1a05dfa0d6374dbe6851e050a072cb08be81` |
| `resolution/mapping.csv` | `98ee8de9abd4affb0543ebbbdb26c0559ecda330df9adceb010e509fd72b4dca` |
| `resolution/resolution_manifest.json` | `6f1e821f19de39b806f6fc313e15fadaef4d78f779cc4796a31af2745e9cfd1d` |

`evidence.json` mencatat semua hashes source/output/status dan assertion hasil; checksum tiap CSV juga tersedia di manifest subset. Parent manifest hash provenance: `5c0b0a953440031f042d1e2ee0d9f06407b03daf682bc31d8f42098a08ea6665`. Jangan gunakan batch ID/full-run expected counts di bawah untuk subset; setiap manifest punya batch identity sendiri. Transaction ownership/preflight/conflict/governance di §3 tetap berlaku, **bukan instruksi untuk mengimpor full dataset**. PostgreSQL subset publish/UI belum diuji dan tidak diotorisasi.

### TDD exporter

Tests ditulis dahulu: RED collection gagal `ModuleNotFoundError` sebelum script ada; GREEN **7 passed** setelah implementasi. Mencakup no-overwrite (bahkan empty output), validasi semua FK dan exact filtered rows, references byte-identik, deterministic bytes lintas direktori, pengecualian neighboring ground truth dan metadata truth, bounds, corrupt-source checksum. Generator hanya digunakan membuat fixture test kecil, bukan meregenerasi paket demo. Final focused regression **60 passed (15,27 s)** (7 exporter + 53 pipeline/SQLite tests sebelumnya); Ruff dan Black check untuk dua file baru serta `git diff --check` lulus. Full suite/network/PostgreSQL tidak dijalankan.

```powershell
$env:TEMP = 'C:/Users/asus/AppData/Local/Temp/opencode'
$env:TMP = $env:TEMP
$env:DATABASE_URL = 'sqlite:///C:/Users/asus/AppData/Local/Temp/opencode/moses-demo100-20261203/test-only.db'
.venv/Scripts/python.exe -m pytest tests/data/test_prepare_synthetic_demo_package.py tests/data/test_ingestion.py tests/data/test_ingestion_negative.py tests/data/test_identity_resolution.py tests/data/test_identity_cli.py tests/data/test_customer360.py tests/data/test_segmentation.py tests/test_james_serving.py tests/test_james_platform.py tests/data/test_persistence.py -q -p no:cacheprovider --basetemp=C:/Users/asus/AppData/Local/Temp/opencode/demo100-final-tests
.venv/Scripts/python.exe -m ruff check scripts/prepare_synthetic_demo_package.py tests/data/test_prepare_synthetic_demo_package.py
.venv/Scripts/python.exe -m black --check scripts/prepare_synthetic_demo_package.py tests/data/test_prepare_synthetic_demo_package.py
```

## 1. Audit referensi paket penuh (bukan pilihan import demo)

Audit awal memverifikasi **seluruh** `inbound/2026-09-06/` (10 CSV sumber + manifest) sebagai sumber exporter; bukan rekomendasi import demo. Jangan potong baris per file tanpa mempertahankan dependensi seperti exporter bounded di atas. Ini mempertahankan referensi antar-tabel. `fixtures/intg_v1/` lebih kecil, tetapi CLI validator saat ini benar-benar menolaknya: exit 1, `unsupported_schema: 1`, schema `null`. Manifest legacy tidak memiliki schema-v2 metadata dan fixture tidak memiliki `customer_visits.csv` / `membership_events.csv` yang dibaca profile builder. Tidak dibuat konversi/subset arbitrer.

- Manifest: `inbound/2026-09-06/generation_manifest.json`.
- **SHA-256 manifest:** `5c0b0a953440031f042d1e2ee0d9f06407b03daf682bc31d8f42098a08ea6665`.
- Schema/generator: `2.0.0`; seed `20260906`; `as_of_date=2026-09-06`.
- Observation interval: `2025-03-07T00:00:00+07:00` sampai `2026-09-06T23:59:59+07:00`.
- **Cutoff profile/segmen:** `2026-09-06T23:59:59+07:00` inklusif; RFM window `(cutoff−365 hari, cutoff]`.
- Batch ID yang dihitung **dengan callable existing** `PostgresIngestionLoader.compute_batch_id(manifest)` (tanpa koneksi DB): `b2ea2cdcedd0ef4df53a4c9fa60513cd4431ddccbe51e8dcc56578319a385e05`. Ini bukan bukti batch sudah ada/PUBLISHED di DB. Batch ID tidak sama dengan hash byte manifest.

Ground truth tidak dipakai resolver/profile/segmen dan tidak termasuk paket sumber. Angka manifest **50.000 Golden latent** dan **11.000 duplicate source records** adalah metadata generator, bukan jumlah hasil resolusi atau jumlah profile. **61.000 baris CRM sumber ≠ 50.640 cluster Golden hasil heuristic ≠ 50.000 pelanggan latent ground truth.** Tidak ada klaim akurasi matching dari kesamaan/perbedaan angka tersebut.

### Volume CSV sumber

| File relatif ke paket | Baris tanpa header |
|---|---:|
| `branches.csv` | 20 |
| `catalogue_items.csv` | 160 |
| `crm_customers.csv` | 61.000 |
| `transactions.csv` | 444.011 |
| `transaction_items.csv` | 1.109.522 |
| `consent_events.csv` | 244.000 |
| `service_cases.csv` | 1.905 |
| `app_events.csv` | 76.603 |
| `customer_visits.csv` | 204.367 |
| `membership_events.csv` | 63.464 |

Validator penuh selesai: **valid=true**, schema `2.0.0`, `errors={}`, `rejections=[]`; `row_counts` aktual cocok dengan seluruh angka tabel di atas. Validasi memeriksa checksum, kontrak dan referensi sumber; manifest menyimpan checksum per tabel. Jangan menyalin direktori ground truth ke inbound.

## 2. Perintah offline yang benar-benar dijalankan

PowerShell dari root repo dengan environment `.venv` yang sudah tersedia; tidak menginstall dependency atau menjalankan service. Root output run ini **`C:/Users/asus/AppData/Local/Temp/opencode/moses-package-20261203`**. Semua path artefak di bawah relatif ke root tersebut, bukan repo. Gunakan root baru saat mengulang: resolver menolak direktori nonempty, profile/segment menolak overwrite.

```powershell
$env:TEMP = 'C:/Users/asus/AppData/Local/Temp/opencode'
$env:TMP = $env:TEMP
$out = "$env:TEMP/moses-package-20261203"
New-Item -ItemType Directory -Force $out | Out-Null
.venv/Scripts/python.exe -m services.data.ingestion.cli --inbound inbound/2026-09-06 --report "$out/validation.json"
.venv/Scripts/python.exe -m services.data.identity.cli --source inbound/2026-09-06/crm_customers.csv --synthetic-aliases --output-dir "$out/resolution"
.venv/Scripts/python.exe -m services.data.customer360.cli --inbound inbound/2026-09-06 --resolution "$out/resolution" --cutoff-at 2026-09-06T23:59:59+07:00 --output "$out/profiles.csv"
.venv/Scripts/python.exe -m services.data.segmentation.cli --inbound inbound/2026-09-06 --resolution "$out/resolution" --cutoff-at 2026-09-06T23:59:59+07:00 --window-days 365 --output "$out/segments.csv"
```

Jalankan berurutan dan hentikan bila exit nonzero; PowerShell tidak otomatis menghentikan semua native commands setelah kegagalan. Percobaan validator pertama timeout 120 detik; run ulang background (lihat status bukti), bukan menganggap timeout sebagai pass. Validator memakai SQLite scratch sementara; `TEMP`/`TMP` diarahkan ke root yang disetujui. CLI ingestion di atas **hanya validasi**: tidak memberikan `--sqlite-staging` dan bukan loader PostgreSQL.

### Hasil aktual resolver dan snapshot

Resolver source-only dengan `--synthetic-aliases`, tanpa prior mapping: 61.000 sources, **50.640 Golden clusters**, 12.336 candidate pairs, **713 REVIEW pairs**, 0 oversized blocks. Flag alias hanya untuk kebijakan synthetic `+srcNN` domain allowlist; bukan kebijakan matching produksi. Skor adalah heuristic, bukan probabilitas terkalibrasi. Versi resolver dan checksum tertera di `resolution/resolution_manifest.json`.

`profiles.csv`: **50.640 baris**. `segments.csv`: **50.640 baris**. Pemeriksaan aktual memastikan key `(golden_customer_id, cutoff_at)` unik dan persis sama pada kedua output; jumlah `source_identity_count` profile = **61.000**. Pada masing-masing output: **49.416 PROVISIONAL**, **1.224 REVIEW_REQUIRED**, **0 APPROVED**. Pair review tidak sama dengan jumlah Golden terdampak. Jangan override status untuk membuat demo terlihat approved.

| Lifecycle | Jumlah baris segmen |
|---|---:|
| ACTIVE | 6.238 |
| AT_RISK | 3.641 |
| CHURNED | 202 |
| DORMANT | 1.966 |
| LOYAL | 12.026 |
| NEVER_TRANSACTED | 1.778 |
| NEW | 2.668 |
| OCCASIONAL | 21.792 |
| REACTIVATED | 198 |
| UNCLASSIFIED | 131 |
| **Total** | **50.640** |

Rule version: `lifecycle-proposed-1.2-christ-new-lifetime-guard` (`services/data/segmentation/snapshot.py`). Label lifecycle bukan approval bisnis. Profile mengagregasi qualifying POS deduplicated sampai cutoff, retained `actual_revenue`, completed visits dan renewal; RFM monetary/frequency memakai window 365 hari, recency memakai aktivitas transaksi/visit/renewal. Data final-state dan mapping retrospektif bukan bukti historical point-in-time/known-at correctness, consent outreach, atau eligibility produksi.

### Artefak dan checksum output

| Path relatif root output | SHA-256 |
|---|---|
| `validation.json` | `aaba19d1f7e8e28237edfdf444ec61ce01c56d959e9f421d3b97fae7c3b5bc76` |
| `profiles.csv` | `64e5316d614feec5870a552830d75ab4ad86047901a309d1a73398a3c5df74c6` |
| `segments.csv` | `a5247f9f8880a1501c6f69564f04f65f886e386a368a22ce02d726c43ababbe2` |
| `resolution/mapping.csv` | `54bb4c62585a65eb48a89466c35c261d5ceb49fb9cec703aecdf5e21ccbf3719` |
| `resolution/decisions.csv` | `6ee59736804cb9a221c6eee790a606b6cef4ca7319e43fbd6e8e2c9221062e23` |
| `resolution/review_queue.csv` | `df92513e736a064e9d0ba187fb5b8ad86c4a5a29a91b2f75a672324dda68a6f9` |
| `resolution/resolution_manifest.json` | `9a76495b162f437883629a5e5781847410481f4b60042a1682aea0c6e832f8ad` |
| `resolution/oversized_blocks.json` | `a5338d955b09046ec0b16f3a9625b7955c763aae07dc722e474e6078745f932f` |

`evidence.json` menyimpan hitungan/status/hash output dan candidate batch ID; `legacy-validation.json` menyimpan penolakan fixture legacy. `validation.json` adalah laporan batch penuh. Artefak temp lokal **tidak otomatis tersedia pada mesin James**: reproduksi dari paket lengkap atau transfer lewat kanal yang disetujui dan cocokkan hash, bukan mengandalkan link temp ini.

## 3. Boundary persistensi yang ada — referensi untuk James, BUKAN resep produksi teruji

Inspeksi semua call site Python menemukan fungsi publish existing, **bukan CLI publish produksi**. `services/data/customer360/publish.py` tidak memiliki `main`/parser. `services/data/customer360/cli.py` hanya menulis CSV. Jangan mengarang `python -m ...publish --...`; contoh callable yang benar terdapat pada `tests/test_james_serving.py::publish`.

Signature aktual:

```python
PostgresIngestionLoader(session_factory).ingest(inbound_dir: str | Path) -> dict[str, Any]
PersistentIdentityRegistry(session).apply_resolution_batch(
    batch_id: str, version_tag: str, resolution_result: dict[str, Any],
    allow_new_clusters: bool = True,
) -> dict[str, Any]
publish_serving_snapshots(
    session_factory, *, profiles: list[dict[str, Any]],
    segments: list[dict[str, Any]], batch_id: str,
    registry_version: str, c360_rule_version: str = "c360-development-v1",
) -> dict[str, Any]
```

Import paths: `services.data.ingestion.pg_loader`, `services.data.identity.registry`, `services.data.customer360.publish`. `resolution_result` adalah typed in-memory hasil resolver (`services.data.identity.resolver.resolve_csv`); **jangan** memberikan path direktori/manifest atau raw CSV string scores sebagai dict tersebut. Builder callable adalah `build_profiles(inbound: Path, resolution: Path, cutoff: datetime, *, identity_mapping=None, identity_status_override=None, identity_status_by_golden=None)` dan `build_segments(inbound: Path, resolution: Path, cutoff: datetime, window_days: int = 365)`.

Tahapan yang harus James verifikasi pada DB terisolasi berizin terlebih dulu:

1. **Read-only preflight:** cocokkan hash manifest/semua tabel, validasi paket utuh, migration/schema/roles dan lokasi target; inventaris existing batch ID/status/checksums, branch codes/business attributes, identity registry/version/mapping, match decisions, dan snapshot keys. Pastikan tidak ada pencampuran sumber real dengan ID sintetis. Pemeriksaan kondisi DB ini belum dilakukan di sini.
2. **Source stage, transaksi sendiri:** loader `ingest` memvalidasi lalu membuka `session_factory()` + `session.begin()`; raw rows, typed rows, event histories dan status `PUBLISHED` berada dalam satu transaksi, PostgreSQL advisory lock per batch. Existing batch hanya `ALREADY_LOADED` bila status `PUBLISHED` dan `table_checksums == manifest['tables']`; selain itu error, investigasi manual, jangan hapus/overwrite. Existing branches boleh reuse hanya bila `branch_name`, `city`, `region`, `active_flag` identik; mismatch gagal. Loader bukan alat dry-run dan tidak boleh dicoba pada produksi untuk memeriksa hasil.
3. **Identity stage, transaksi terpisah:** `apply_resolution_batch` memakai Session caller tetapi **memanggil `session.commit()` sendiri** (registry.py); jangan menaruhnya di outer `session.begin()` dengan asumsi dapat rollback seluruh source/identity/publish sekaligus. Pada exception caller harus rollback/close sesi; jangan lanjut publish. `register_version_if_absent` tidak membuktikan existing algorithm/parameters cocok: bandingkan metadata/version lebih dahulu. Registry menolak sumber lama hilang, silent split/merge dan perubahan bukti match-decision replay; preserves published Golden IDs. Fresh offline IDs/counts di dokumen ini hanya berlaku untuk run tanpa prior registry. Ambil `get_existing_mapping()` dengan otorisasi dan selesaikan konflik sebelum menulis; jangan memaksakan fixture ground truth sebagai mapping/approval.
4. **Rebuild setelah identity reconcile:** published IDs bisa berbeda dari fresh-run IDs. Pastikan profile DAN segmen memakai mapping registry yang sama dan cutoff yang sama. `build_profiles` mendukung `identity_mapping`/status map; `build_segments` membaca file resolver mapping langsung, sehingga mengganti profile mapping saja tidak cukup. Buat bundle resolver baru yang sah dengan prior mapping (`identity.cli --prior-mapping` mensyaratkan schema resolver, bukan ground truth), lalu verifikasi mapping/hash/coverage dan kedua key sets. Konflik registry berarti stop dan review; bukan klaim bahwa CLI otomatis menyelesaikan semua konflik.
5. **Serving stage, transaksi sendiri:** `publish_serving_snapshots` membutuhkan sessionmaker, source batch berstatus `PUBLISHED` dan RegistryVersion existing. Fungsi membuka `session_factory.begin()`, memanggil `save_profile_snapshots(..., commit=False)` serta `save_segmentation_snapshots(..., commit=False)`, dan commit/rollback **kedua tabel bersamaan**. Ia menolak input kosong, duplicate keys atau Golden/cutoff sets yang berbeda. Registry-version existence bukan bukti mapping disetujui/cocok; preflight caller tetap wajib. Persistence adapter menormalisasi tipe dan menolak conflicting immutable replay; inventaris snapshot/version/rules sebelum retry. Gunakan callable dengan rows tervalidasi, bukan menganggap CSV CLI otomatis dipublish.
6. **Read-back checkpoint:** James perlu membuktikan source counts/checksums, mapping coverage, pair-review queue, profile+segment key equality/counts/status/version, replay identik dan rollback konflik di PostgreSQL terisolasi; simpan bukti sebelum meminta authorization deployment. Publish return `governance_status='PROVISIONAL'` tidak sama dengan identity `APPROVED`, acceptance bisnis, atau izin targeting. Bila serving publish gagal, source/identity yang sudah commit tetap ada; recovery terpisah, bukan klaim transaksi end-to-end.

Tidak disediakan executable production loader baru, URL DB, seed approvals, atau SQL mutasi. Urutan di atas adalah daftar boundary dan precondition dari kode, **belum acceptance PostgreSQL**.

## 4. Bukti tes dan keterbatasan

- Offline CLI resolver/profile/segment berhasil dengan hasil aktual di atas; assertion unik/equal keys serta total source coverage lulus.
- Pemanggilan pertama import loader/collection tests tanpa `DATABASE_URL` gagal karena guard konfigurasi. Tidak membuka `.env`; ulang dengan URL **SQLite lokal temp**, bukan secret/target PostgreSQL. `compute_batch_id` callable lalu berhasil dan cocok dengan ID di atas.
- Tes pipeline 32 passed (9,62 s); tes serving/loader/persistence berbasis SQLite **21 passed (5,34 s)** dengan konfigurasi environment dan temp yang sama, perintah tambahan `.venv/Scripts/python.exe -m pytest tests/test_james_serving.py tests/test_james_platform.py tests/data/test_persistence.py -q -p no:cacheprovider --basetemp=C:/Users/asus/AppData/Local/Temp/opencode/moses-package-persistence-tests-20261203`.

```powershell
$env:TEMP = 'C:/Users/asus/AppData/Local/Temp/opencode'
$env:TMP = $env:TEMP
$env:DATABASE_URL = 'sqlite:///C:/Users/asus/AppData/Local/Temp/opencode/moses-package-20261203/test-only.db'
.venv/Scripts/python.exe -m pytest tests/data/test_ingestion.py tests/data/test_ingestion_negative.py tests/data/test_identity_resolution.py tests/data/test_identity_cli.py tests/data/test_customer360.py tests/data/test_segmentation.py -q -p no:cacheprovider --basetemp=C:/Users/asus/AppData/Local/Temp/opencode/moses-package-tests-20261203
```

Validasi batch penuh berhasil (exit 0; detail §1). Total tes terpilih **53 passed**, bukan full suite. Review independen/quality gate repo keseluruhan/PR dikelola parent session, tidak diklaim selesai oleh handoff ini. Audit awal tidak menambah script; exporter bounded pada pembaruan di atas memiliki siklus RED/GREEN dan tests tersendiri. PostgreSQL integration suite **tidak dijalankan**; SQLite contract tests bukan penggantinya.
