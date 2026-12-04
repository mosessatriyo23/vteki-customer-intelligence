# FINAL HANDOFF DATA & AI — V-TEKI Customer Intelligence

**Dokumen:** `docs/moses_data_ai/FINAL_HANDOFF_MOSES.md`  
**Tanggal:** 4 Desember 2026 (WIB)  
**Versi:** 1.0 — laporan penyerahan pekerjaan untuk tugas proyek/capstone  
**Status:** kontribusi diserahkan dengan batas integrasi dan pekerjaan outstanding; bukan pernyataan seluruh proyek selesai.

## Pembaruan integrasi staging — 4 Desember 2026

Catatan ini memperbarui status runtime pada bagian-bagian historis di bawah; bukan pengesahan UAT atau Production. Sumber bukti adalah output terminal pada sesi operator dan screenshot pengguna; lampiran bukti tersanitasi belum dihimpun dalam repo.

- Database isolated Docker pengujian lama dilaporkan James sudah dihapus. Dengan persetujuan pemilik, demo100 dipublish satu kali ke project Neon baru milik Moses, `vteki-demo100-staging`, database `neondb`. Branch default bernama `production` pada project demo ini bukan Production James.
- Kode migrasi/publisher menggunakan snapshot bersih repo tim `2d51d9f1b499518357dbd4e54259b17dde30c18d`. Migrasi mencapai `0027_prediction_usage_authorization`. Publisher melaporkan `PUBLISHED`, checksum ZIP cocok, dan read-back sumber/mapping/snapshot berhasil.
- Pembacaan ulang DB menghasilkan 100 profil, 100 segmen, seluruh identity `PROVISIONAL`, 803 transaksi sumber, 761 transaksi qualifying, retained revenue 1.267.334.972 (bukan CLV), 375 visits, dan 41 renewals. Distribusi lifecycle sesuai acuan demo100.
- Role runtime API dan worker diprovisikan melalui skrip repo. Neon menolak pengaturan atribut `NOSUPERUSER`; skrip runtime dijalankan tanpa atribut tersebut, lalu hasil `rolsuper=false`, `rolcreatedb=false`, dan `rolcreaterole=false` diverifikasi untuk role runtime. Role API berhasil membaca profil/segmen. Admin aplikasi demo telah dibuat; kredensial tidak dimuat dalam laporan.
- Staging tersedia di https://vteki-customer-intelligence-three.vercel.app/. Smoke terautentikasi membuktikan halaman web, health/database, login, dan Golden `limit=1` berhasil HTTP 200. Permintaan Golden `limit=200` dua kali melebihi batas tunggu klien 90 detik; itu bukan bukti status HTTP tertentu dari server.
- Screenshot pengguna berikutnya menunjukkan 100 Golden pada Ringkasan, dengan label sintetis dan 100 `PROVISIONAL`. Pengguna juga melaporkan request `me` HTTP 500. Penyebabnya belum terdiagnosis. Pemeriksaan log Vercel tidak menghasilkan log yang dapat digunakan; ini bukan bukti nol error. SHA deployment lengkap belum diverifikasi, meskipun screenshot Source menunjukkan merge PR #102.
- Kesimpulan: jalur data ke web telah terlihat berhasil pada satu pemuatan, tetapi stabilitas API, pengujian browser menyeluruh, dan acceptance belum lulus. Data Sistem, NBA, kampanye, dan model tidak otomatis terisi dari Golden. Dataset generator penuh belum dipublish. Production James tidak diubah.
- Rencana berikutnya: stabilkan staging demo100, verifikasi DB → API → UI dan lampirkan bukti; baru susun jalur dataset sintetis penuh pada target yang disetujui. Tidak ada persetujuan serving model atau identity approval baru.

## 1. Identitas, tujuan, dan ruang lingkup

| Atribut | Keterangan |
|---|---|
| Penanggung jawab | Moses |
| Nama lengkap dan NIM | Belum dicantumkan; perlu dilengkapi pemilik sebelum pengumpulan akademik. Tidak disimpulkan dari username/email. |
| Peran | Orang 1 — Data & AI/ML |
| Proyek | V-TEKI Customer & Revenue Intelligence Platform |
| Sumber data | Dataset generator akademik sintetis milik proyek; bukan data pelanggan operasional nyata |
| Tujuan kontribusi | Menyediakan data tervalidasi, identitas Golden yang terlacak, profil dan segmentasi, eksperimen prediktif yang dapat diperiksa, serta paket integrasi dengan provenance dan batas pemakaian yang jelas |

Laporan ini membedakan **implementasi kode**, **hasil pengujian**, **artefak development**, **bukti integrasi isolated**, dan **acceptance Production**. Kelima hal tersebut tidak saling menggantikan. Tidak ada persentase penyelesaian, model winner, persetujuan reviewer, atau hasil bisnis yang dibuat untuk melengkapi laporan.

### 1.1 Pembagian tanggung jawab

- **Moses:** `generator/`, `services/data/`, `fixtures/`, pengujian data dan kontrak sisi data, `docs/moses_data_ai/`, serta K-01–K-05 dan representasi K-12.
- **Christ:** kebijakan dan semantik bisnis, domain `services/decision/`, kontrak K-06–K-11, dan koordinasi UAT bisnis.
- **James Marvin (satu orang):** API, database, worker, deployment, frontend, dan wiring integrasi.

Batas arsitektur yang dipertahankan: kalkulasi/transformasi domain tidak melakukan penulisan database secara tersembunyi; persistence hanya melalui jalur orchestration/adaptor yang disepakati. Modul yang bernama `persistence.py`/loader adalah bagian batas integrasi, bukan dasar untuk menyebut seluruh `services/data/` bebas IO. Kode lintas tim yang dikerjakan untuk blocker bersama dicatat terpisah pada §7.

## 2. Ringkasan hasil yang diserahkan

| Area | Hasil pekerjaan | Batas klaim |
|---|---|---|
| Generator dan ingestion | Sumber sintetis multitable, validasi kontrak/manifest/checksum, laporan kualitas, dan jalur staging/source | Validasi file tidak membuktikan data sudah masuk DB deployment |
| Golden identity | Resolver, registry/mapping, status identitas dan provenance | Mapping PROVISIONAL bukan identity approval dan bukan izin targeting |
| Customer 360 | Builder profil, cutoff, transaksi qualifying, retained revenue, kunjungan, renewal, serta jalur publish | Retained revenue historis bukan CLV prediktif |
| Segmentasi | Snapshot lifecycle dan RFM development dengan versi aturan | RFM tersedia sebagai diagnostik, bukan klaim tambahan scope MVP; kebijakan serving tetap milik Christ |
| Fitur dan label | Registry/fitur dan label churn 90 hari dengan aktivitas transaksi, kunjungan, dan renewal | Coverage point-in-time historis identitas/koreksi masih belum terbukti penuh |
| Eksperimen churn | Training temporal, evaluasi pembanding, inference JSON, diagnostik, kontribusi fitur dan kalibrasi | Development-only, tidak ada model winner atau promosi Production |
| Propensity | Eksperimen retail/renewal, inference, atribusi matematis dan monitoring offline | Belum produser propensity serving yang disetujui |
| CLV | Kalkulator formula/proyeksi dengan retention factor eksplisit dan aturan revenue | Belum ada tabel retention factor empiris 12 bulan yang disetujui; bukan model CLV final |
| Safety/replenishment | Adapter consent dan service cases; kalkulator replenishment per kategori | Adapter belum otomatis wired ke NBA; cycle dan kebijakan kategori belum disahkan |
| Paket integrasi | Demo100, subset review churn79, verifier acuan dan runner isolated | Bukan loader Production DB nonkosong; churn79 tidak boleh diremap agar cocok demo100 |

## 3. Inventaris implementasi dan kontrak

### 3.1 Modul utama

| Lokasi | Fungsi dan keluaran |
|---|---|
| `generator/` | Pembuatan dataset sintetis sumber untuk eksperimen dan integrasi akademik |
| `services/data/ingestion/` | Kontrak sumber, validasi, quality report, business/transaction events, staging/source dan adaptor loader PostgreSQL |
| `services/data/identity/` | Resolusi identitas, registry dan Golden mapping |
| `services/data/customer360/` | Profil pelanggan, publish dan adaptor persistence |
| `services/data/segmentation/` | Snapshot lifecycle/RFM, behavioral segmentation dan adaptor persistence |
| `services/data/features/` | Snapshot fitur dan registry fitur |
| `services/data/eda/` | Pelaporan eksplorasi sumber dan Golden |
| `services/data/models/` | Label, eksperimen/inference churn dan propensity, CLV, diagnostik/kalibrasi, alasan skor, inventaris development, kontrak prediksi dan validasi review |
| `services/data/monitoring/` | Utilitas drift offline; tidak membuktikan monitoring deployment sudah berisi pengukuran |
| `services/data/safety_adapters.py` | Transformasi consent ke K-10 dan service cases ke masukan complaint dengan penolakan kondisi tidak sah |
| `services/data/replenishment.py` | Kalkulasi berbasis WIB dan cycle eksplisit per kategori |

### 3.2 Kontrak sisi data

| ID | Berkas/representasi | Status penyerahan |
|---|---|---|
| K-01 | `contracts/K-01_golden_customer_id.json` | Skema identitas Golden tersedia |
| K-02 | `contracts/K-02_catalogue_item.json` | Skema catalogue tersedia |
| K-03 | `contracts/K-03_feature_definition.json` | Skema definisi fitur tersedia; bukan registry promosi model |
| K-04 | `contracts/K-04_prediction_record.json` | Mendukung representasi producer development; lolos skema bukan serving approval |
| K-05 | `contracts/K-05_segment_membership.json` | Skema membership segmen tersedia; temporal membership `valid_from`/`valid_to` masih perlu ditutup |
| K-12 | `fixtures/intg_v1/` dan `generation_manifest.json` | Fixture integrasi legacy, bukan berkas `K-12*.json`; representasi pembekuan perlu keputusan eksplisit |

Baseline `INTG-v1.0` membekukan **K-06–K-11**, bukan otomatis K-01–K-05/K-12. Usulan Moses tercatat dalam `CR-INTG-001_MOSES_BASELINE_REQUEST.md`. Pengguna melaporkan persetujuan mentor secara lisan saat mentoring; referensi tertulis dan rincian scope CR belum dilampirkan. Manifest tidak diubah dan CR tidak dinyatakan selesai. Persetujuan dokumen bisnis Christ tidak otomatis menyetujui model/run Moses.

## 4. Paket data demo100 dan acuan pembacaan

### 4.1 Paket yang sudah diserahkan melalui repo

- Berkas: `fixtures/demo_packages/SINTETIS-demo100-20261203.zip`.
- SHA-256: `c88fb8ee48b001bf2d20eaefdeb413e85650f0b14308f716f5f36c5be1b6449d`.
- Cutoff: **2026-09-06T23:59:59+07:00**, bukan tanggal penyerahan.
- Pemilihan: 100 baris CRM pertama dari sumber generator; **bukan sampel representatif** atau klaim 100 pelanggan riil unik.
- Nama pelanggan dipertahankan dari sumber generator; tidak membuat nama pengganti `SINTETIS-*`. Label sintetis diterapkan pada dataset/UI.

| Isi sumber | Jumlah baris |
|---|---:|
| CRM | 100 |
| Transaksi mentah | 803 |
| Transaction items | 2.045 |
| Branches / catalogue | 20 / 160 |
| App events | 131 |
| Service cases | 4 |
| Consent | 400 |
| Membership events | 123 |
| Visits | 375 |
| Profile / segment | 100 / 100 |

Seluruh identitas keluaran berstatus **100 PROVISIONAL, 0 APPROVED**. Paket tidak menyediakan izin targeting atau kontak keluar ke alamat/telepon generator.

### 4.2 Nilai acuan yang tidak boleh tertukar

| Metrik profil | Nilai |
|---|---:|
| Qualifying transactions | 761 |
| Retained revenue historis | 1.267.334.972 satuan sumber, tidak diskalakan |
| Visits | 375 |
| Renewals | 41 |

803 adalah jumlah transaksi mentah, bukan qualifying transactions 761. Retained revenue tersebut **bukan CLV**. Windowed RFM monetary/frequency tidak disamakan dengan agregat profil lifetime.

Acuan seluruh field: `GENERATOR_DEMO100_COMPARISON.md`. Verifier `scripts/verify_demo100_reference.py` mengunci hash ZIP. Kesetaraan seluruh field perlu ekspor PostgreSQL; pembandingan API hanya mencakup field yang diekspos endpoint.

### 4.3 Jalur publish dan status lingkungan

`scripts/run_synthetic_isolated_publish.py` mengorkestrasi source ingestion → persistent identity → rebuild berbasis mapping tersimpan → publish profile/segment → read-back. Guard mewajibkan PostgreSQL kosong yang baru dimigrasikan, dengan pengecualian singleton coverage yang ditanam migrasi. Pengulangan pada DB terisi ditolak. Tahap commit terpisah: **bukan transaksi atomik menyeluruh dan bukan rollback otomatis**.

- **CI:** regresi PostgreSQL isolated publish/repeat rejection pernah lulus melalui PR #97.
- **Laporan operator James/Antigravity:** PostgreSQL 16 isolated berisi 100 profil/100 segmen, field equality tanpa mismatch, dan alur API → Customer 360 → Ringkasan lulus. Ini dicatat sebagai **laporan operator**, bukan pengujian ulang langsung oleh penyusun laporan ini. Laporan operator lengkap bertanggal/bertanda commit dan bukti tangkapan layar yang tersanitasi **belum dilampirkan** pada dokumen ini; minta sebelum menjadikannya bukti akademik independen.
- **Production:** audit terautentikasi sebelumnya mendapatkan Data Sistem 0 dan Golden 0; 100 fixture legacy bukan hasil publish demo100. Itu observasi historis, bukan query terbaru pada tanggal penyerahan.
- **Staging terbaru:** lokasi/keterjangkauan DB isolated dan akses deployment masih belum tersedia pada sesi penyusunan; belum ada bukti browser terbaru.

## 5. Eksperimen AI/ML dan batas ilmiah

### 5.1 Churn development

Identitas model yang diaudit: **`moses-fitted-churn-dev-1.0`**, fitur `event-time-dev-1.0`, label `christ-churn90-three-events-dev-1.2`.

Label mempertimbangkan POS `COMPLETED`/`PARTIAL_REFUND`, kunjungan `COMPLETED`, dan membership `RENEWAL`. Horizon yang belum lengkap tidak diubah menjadi label negatif. Kode tiga-event sudah tersedia; pernyataan lama bahwa `labels.py` hanya memakai transaksi tidak menggambarkan kode saat laporan ini disusun.

Tujuh prediktor yang dicatat: recency, tenure, purchase count 60/90/365 hari dan retained revenue 90/365 hari. Evaluasi historis menggunakan train cutoff Maret dan holdout Juni 2026. Metrik berikut berasal dari audit artefak yang sudah dicatat, **tidak dihitung ulang untuk laporan ini**:

| Pembanding | ROC-AUC | Average precision | Brier |
|---|---:|---:|---:|
| Aturan recency | 0,65908 | 0,32887 | 0,15092 |
| Logistic mentah | 0,90339 | 0,59112 | 0,09264 |
| Pohon dangkal | 0,89984 | 0,55055 | 0,08733 |

Metrik agregat sintetis bukan bukti generalisasi pada pelanggan operasional. Diagnostik subgroup menemukan keterbatasan; isotonic calibration pada eksperimen tiga-fold terpisah tidak memperbaiki generalisasi. Tidak dinyatakan ada model winner, model final, fairness acceptance, atau promosi Production.

Snapshot September menghasilkan **50.640 record**, seluruhnya **SCHEMA_PARTIAL**. Band LOW/MEDIUM/HIGH/VERY_HIGH: **37.378 / 11.952 / 1.306 / 4**. Validasi skema dan importer menerima data untuk **review non-serving**, bukan pemakaian NBA. Kekurangan mencakup prediction ID/expiry producer dan rekonsiliasi status kontrak/kalibrasi/teks; jangan diisi fiktif atau mengubah flag historis agar lolos gate.

Rincian: `CHURN_MODEL_AUDIT_2026-12-03.md`, `MODEL_CARD_FITTED_CHURN_DEV_1_0.md`, dan `CHURN_MODEL_REVIEW_HANDOFF_2026-12-03.md`.

### 5.2 Distribusi artefak review

- Subset repo: `fixtures/demo_packages/SINTETIS-churn-review79-20261203.zip`.
- SHA-256: `3543376b077837ecc2091ef97c3314af24330e2ed425e9258ecd52a654c65b91`.
- 79 record asli development, bukan sampel representatif, seluruhnya SCHEMA_PARTIAL. Manifest dan record harus diambil dari ZIP yang sama.
- Registry identitasnya berbeda dari demo100; **tidak boleh remap UUID atau menggabungkan identitas untuk memaksa import**.
- Artefak model/prediksi penuh berada di lokasi lokal yang diabaikan Git; clean checkout tidak otomatis memilikinya. Paket review penuh belum dinyatakan terkirim kepada reviewer independen.
- Nama reviewer independen, keputusan review, registry/promosi, dan izin serving untuk run ini belum tersedia.

### 5.3 Propensity, CLV, dan penjelasan

Eksperimen propensity retail/renewal, kalibrasi, inference JSON, importance, dan monitoring offline tersedia. Hasil yang lemah dan eksplorasi setelah melihat holdout dicatat, bukan dipromosikan sebagai pembuktian model terbaik. Sumber: `PROPENSITY_EXPERIMENT_FINDING_DEV_2026-11-19.md`, `RENEWAL_ABLATION_FINDING_DEV_2026-11-19.md`, `CALIBRATED_PROPENSITY_MONITORING_DEV_2026-11-22.md`.

CLV membutuhkan retention factor empiris 12 bulan dengan provenance eksplisit; faktor 0,7 atau `1 - churn_score` tidak dipakai sebagai pengganti. Diagnostik retensi 90 hari bukan tabel retention factor CLV 365 hari.

Penjelasan kontribusi dan pengisian bertahap alasan tersedia di producer development. Alasan model dibedakan dari faktor konteks aturan bisnis. Tidak membuat alasan tambahan tanpa bukti. Persetujuan taksonomi bisnis tidak mengubah artefak lama atau status review secara otomatis.

## 6. Bukti pengujian dan cara reproduksi

| Bukti | Hasil dan lingkup | Waktu/status |
|---|---|---|
| Kontrak K-01–K-05 + safety adapters + replenishment | **119 passed**, SQLite/offline | Dijalankan langsung saat menyusun laporan ini; bukan full suite |
| Verifier acuan demo100 | Perintah selesai sukses; hash ZIP dan referensi diperiksa | Dijalankan langsung saat menyusun laporan ini; tanpa DB/network |
| Hash kedua ZIP repo | Cocok dengan hash pada §4 dan §5 | Diperiksa langsung saat menyusun laporan ini |
| Pengujian fokus review churn | **168 passed**, menurut handoff review 3 Desember | Bukti historis; tidak diulang untuk laporan ini |
| PostgreSQL publisher isolated | Regresi publish dan repeat rejection tersedia/lulus pada CI PR #97 | Bukti CI historis; PostgreSQL lokal tidak tersedia pada sesi ini |
| CI integrasi pool/audit | Backend/security/PG, build frontend, Playwright lulus sebelum PR #100 merge | Bukti CI perubahan lintas tim, bukan bukti data tampil di Production |
| UI error isolation terbaru | **20 mock-network Playwright passed**, build frontend dan diff check lulus | Pekerjaan lokal belum commit; bukan live acceptance |

Hasil yang disebut dijalankan langsung pada sesi penyusunan berasal dari sesi 4 Desember 2026, branch `fix/workspace-load-error-visibility`, basis kode `3ee3973` dengan perubahan UI lokal; remote telah memiliki tambahan dokumentasi PR #101. Log mentah pytest/Playwright sesi dan laporan hash lengkap belum dilampirkan sebagai arsip repo. Verifier menyimpan output sementara di lingkungan penyusun, bukan bukti yang otomatis diterima dari clean checkout. Sebelum penyerahan akademik final, lampirkan rekaman verifikasi tersanitasi atau jalankan ulang perintah berikut dan catat hasilnya; tidak perlu mengekspor PII atau kredensial.

Perintah verifikasi yang benar-benar digunakan pada sesi penyusunan:

```powershell
$env:DATABASE_URL = 'sqlite://'
.venv\Scripts\python.exe -m pytest tests/contracts/test_data_contracts_k01_k05.py tests/data/test_safety_adapters.py tests/data/test_replenishment.py -q
.venv\Scripts\python.exe -m scripts.verify_demo100_reference
Get-FileHash fixtures/demo_packages/SINTETIS-demo100-20261203.zip -Algorithm SHA256
Get-FileHash fixtures/demo_packages/SINTETIS-churn-review79-20261203.zip -Algorithm SHA256
```

Tidak diklaim menjalankan ulang full suite, seluruh eksperimen ML, Ruff/Black/Mypy, PostgreSQL, browser Production, atau UAT resmi untuk laporan ini. Jumlah tes historis berbeda menurut commit dan scope; tidak dijumlahkan sebagai ukuran tunggal hasil kerja.

## 7. Kontribusi integrasi bersama dan pekerjaan lokal

### 7.1 Blocker koneksi API — PR #100

Perbaikan lintas area dilakukan atas permintaan pengguna dan sudah masuk `main` pada **`3ee3973`**. Kandidat akar masalah direproduksi lokal: audit sinkron menunggu pool sebelum request session cleanup selesai, menghambat event loop. Perbaikan menunggu lifecycle request selesai dan memindahkan persistence yang tetap awaited ke worker thread, dengan cancellation shield.

Default serverless berubah dari minimum paksa 5 pooled + 10 overflow menjadi **1 pooled + 0 overflow**, timeout tetap 15 detik; env valid tetap dihormati. Ini batas per proses, bukan jaminan budget koneksi deployment global. SHA deployment aktif dan log timeout pascadeploy belum diverifikasi; tidak dinyatakan insiden Production resolved.

### 7.2 Transparansi error dashboard — belum diserahkan sebagai perubahan main

Branch lokal **`fix/workspace-load-error-visibility`** memisahkan keberhasilan/kegagalan sumber, mempertahankan Golden yang berhasil saat panel lain gagal, menampilkan error alih-alih 0 palsu, mencegah fixture fallback saat fetch gagal, serta memperbaiki retry/401 dan request tumpang tindih. Dua temuan review awal ditutup; review ulang tidak menemukan blocker pada jalur yang diperiksa.

Empat file UI/e2e berubah, tanpa perubahan dataset/API bisnis. Status saat laporan disusun: **lokal, belum commit/push/PR/deploy**; menunggu persetujuan langkah berikutnya. Tidak dianggap fitur yang sudah tersedia di web.

Pemeriksaan skrip status skor Christ saat ini menghasilkan **10/11**, bukan 7/11: kombinasi kontrak non-serving + pending review masih mendapat label menunggu reviewer. Ini gap terpisah dari error isolation dan belum diperbaiki dalam branch tersebut.

## 8. Outstanding dan dependensi penutupan

| Butir | Penanggung jawab tindak lanjut | Kriteria penutupan |
|---|---|---|
| Akses isolated dan staging | James Marvin; Moses memverifikasi data | DB yang sudah dipublish dapat dijangkau, Preview memakai DB yang benar setelah izin; tidak ulang publish DB terisi |
| Data tampil sesuai penempatan | James Marvin + Moses | Golden API, nama/metrik Customer 360, Ringkasan, batch/cutoff dan ekspor sesuai acuan; screenshot dan browser UAT tersedia |
| Stabilitas Production | James Marvin | SHA aktif, effective pool, observasi request dan log timeout pascadeploy dengan rentang waktu; ketiadaan log bukan 0 error |
| Preflight Neon nonkosong | James Marvin + pemilik DB; Moses memeriksa reference | Target, schema/counts, konflik registry/source/mapping, loader, idempotency/abort, rollback, backup/restore plan dan izin eksplisit |
| Kontrak producer/model | Moses + Christ | Rekonsiliasi prediction ID/expiry, kalibrasi, alasan bisnis dan versi kontrak tanpa mengarang field |
| CLV/propensity/lifecycle serving | Moses + Christ | Producer dan kebijakan/retention factor yang sah, lineage dan evaluasi; tidak memakai revenue profil sebagai CLV |
| Safety inputs NBA | James Marvin untuk wiring; Moses adaptor; Christ semantik | Exact approved identity, consent/complaints/eligibility/suitability dari sumber sah, fail-closed dan regression tests |
| Replenishment | Moses + Christ | Cycle table dan kategori disetujui; kalkulator saja tidak cukup |
| Review/promosi model | Reviewer independen dan admin berwenang; Moses menyerahkan artefak | Review bukan pembuat/pengunggah, registry/promotion dan usage authorization terpisah |
| UAT resmi | Christ + penguji independen + tim | 14 skenario dipetakan ke bukti UI/API/DB dan hasil aktual; sign-off tidak dibuat oleh laporan ini |
| CR dan K-12 | Moses + Christ + mentor | Scope/representasi dan referensi persetujuan tertulis, perubahan lewat mekanisme CR |
| Gap kontrak/integrasi lain | Moses/James/Christ menurut area | Temporal K-05, `GET /features`, skenario I-14, serta K-11 audit dan korelasi lintas alur ditutup dengan bukti masing-masing |

## 9. Batas demo, keamanan, dan acceptance

1. Paket adalah **SYNTHETIC / PROVISIONAL**, tidak disajikan sebagai CRM nyata. Fixture legacy bukan Golden hasil ingest.
2. Tidak membuat customer baru/seed, meremap Churn79, approve identity, atau memberi consent/eligibility positif untuk memenuhi gate.
3. NBA `NO_ACTION` merupakan hasil sah ketika prasyarat belum terpenuhi. Campaign simulator berstatus Active bukan bukti worker selesai, pengiriman nyata, outcome, atau uplift.
4. Tidak ada izin ingest Neon Production. Tidak mengubah `DATABASE_URL` Production; backup/restore/test restore memerlukan izin terpisah.
5. Tidak ada kredensial, kontak, nama customer, atau pemetaan Golden ID lengkap dalam laporan ini. Akses dibagikan lewat kanal aman; akun demo yang pernah terekspos perlu dirotasi oleh pemilik platform.
6. UAT dry run Christ dan laporan UAT James berbeda lingkup. Keduanya tidak digabung menjadi klaim 14/14 resmi; UAT terintegrasi tetap perlu bukti dan pengesahan.
7. Dashboard Golden dapat menampilkan transaksi/revenue/visits/renewals/lifecycle yang sah tanpa berpura-pura memiliki CLV/churn siap pakai. Panel berbeda tidak diisi dengan salinan agregat Golden.

## 10. Daftar dokumen penyerahan utama

- `MOSES_CURRENT_HANDOFF.md` — indeks historis; baca tanggal pembaruan, bukan menganggap semua status lama masih berlaku.
- `SYNTHETIC_DATA_PACKAGE_HANDOFF_2026-12-03.md` dan `fixtures/demo_packages/README.md` — isi paket dan prosedur penyerahan.
- `GENERATOR_DEMO100_COMPARISON.md` — acuan full-field PostgreSQL dan batas field API.
- `CHURN_MODEL_AUDIT_2026-12-03.md` dan `CHURN_MODEL_REVIEW_HANDOFF_2026-12-03.md` — identitas artefak dan batas ilmiah/serving.
- `CHURN_REVIEW_PACKAGE_TRANSFER.md` — transfer subset review tanpa remap identitas.
- `CONSENT_COMPLAINT_ADAPTER_HANDOFF_2026-12-03.md` dan `REPLENISHMENT_CALCULATOR_HANDOFF.md` — adaptor murni dan kebijakan yang belum tersedia.
- `CR-INTG-001_MOSES_BASELINE_REQUEST.md` — usulan baseline sisi data.
- `CAPSTONE_REQUIREMENT_ALIGNMENT.md` — penelusuran historis 17 November pada commit `6f1c3db`, **bukan matriks gap terkini**. Klaim model belum dilatih dan sejumlah isu lama telah tergantikan. Untuk kondisi kini gunakan §8 laporan ini, audit model terbaru, serta `docs/christ_business/approved/target_definitions.md` v1.5 dan `reason_taxonomy.md` sesuai status persetujuan yang dicatat Christ.
- `MODEL_CARD_FITTED_CHURN_DEV_1_0.md` dan `INDEPENDENT_ML_CLOSURE_2026-11-22.md` — model development dan batas penutupan mandiri.
- Audit runtime 3 Desember berada pada branch/PR #99 (`RUNTIME_AUDIT_AND_JAMES_ACTIONS_2026-12-03.md`); bukan diasumsikan sudah ada pada main.
- Handoff Christ: `docs/christ_business/approved/FINAL_HANDOFF_CHRIST.md` pada `origin/main` melalui PR #101; digunakan sebagai referensi lintas peran, bukan pengganti bukti Moses.

## 10A. Lampiran teknis — struktur generator dan EDA

**Ditambahkan 4 Desember 2026.** Bagian ini melengkapi ringkasan §2–§4 dengan inventaris yang diperiksa pada kode sumber, bukan hasil regenerasi atau pengujian baru. Cakupan hitungan adalah deklarasi `inbound_schemas` dan `truth_schemas` dalam `generator/generate.py` serta kontrak `TABLES` pada `services/data/ingestion/contracts.py`; **bukan klaim inventaris seluruh berkas repository**. Dokumen ini sebelumnya belum memuat seluruh struktur sumber dan cakupan EDA tersebut.

### 10A.1 Lapisan data dan skala yang tidak boleh disamakan

| Lapisan | Isi dan unit observasi | Batas penggunaan |
|---|---|---|
| Sumber sintetis observable | **10 CSV sumber + `generation_manifest.json`** per batch; CRM adalah identitas sumber, transaksi adalah baris sumber yang dapat mengandung replay | Masukan ingestion/resolver/profil/EDA setelah validasi; bukan pelanggan operasional |
| Evaluation truth | **3 CSV + 1 JSON** di direktori terpisah; identitas laten, trajectory dan replay yang diketahui simulator | Hanya audit/evaluasi terisolasi; tidak untuk fitur, training, label produksi, serving atau ingestion Production |
| Turunan pipeline | Mapping resolver, profil Golden, segmentasi, snapshot fitur, label dan prediksi | Bukan berkas sumber yang langsung ditulis `generate.py`; masing-masing memerlukan provenance, cutoff dan aturan sendiri |
| Paket demo100 | Subset sumber dan hasil turunan yang dirangkum §4 | 100 baris CRM, bukan dataset penuh dan bukan sampel representatif |

Default kode generator: `--customers 50000`, seed `20260906`, `--as-of-date 2026-09-06`, output `./inbound/2026-09-06`, truth `./generator/ground_truth`. Generator menambah `round(customers * 11000 / 50000)` varian identitas sumber: konfigurasi default menghasilkan rancangan **50.000 pelanggan laten + 11.000 varian = 61.000 baris CRM**, bukan 61.000 orang unik yang sudah disahkan. Nilai **61.000 identitas sumber** juga dilaporkan dalam EDA historis dataset penuh (§10A.6). Ini berbeda dari 100 CRM pada demo100, maupun jumlah Golden hasil resolver yang tidak harus sama dengan truth simulator.

`GENERATOR_VERSION` dan `SCHEMA_VERSION` pada kode adalah `2.0.0`. Rentang simulasi ditetapkan dari tanggal as-of dikurangi **548 hari**, pukul 00:00 WIB, sampai tanggal as-of pukul 23:59:59 WIB. UUID sumber dibuat deterministik melalui UUIDv5 dengan seed, jenis entitas, dan indeks; determinisme byte diklaim hanya untuk versi generator dan runtime Python yang sama. RNG menggunakan `random.Random` (MT19937); keberadaan NumPy/Pandas/Faker tidak menentukan aliran acaknya.

### 10A.2 Inventaris lengkap 10 CSV sumber pada deklarasi generator

Nama kolom di bawah adalah kolom nyata pada generator dan kontrak ingestion schema 2.0.0. **PK berlaku per tabel/batch**, bukan bukti bahwa identifier boleh digunakan lintas registry atau lintas paket tanpa verifikasi. Semua nilai kontak tetap sintetis dan tidak boleh dipakai untuk menghubungi pihak luar.

| Berkas dan grain | PK dan relasi | Kelompok field yang dihasilkan |
|---|---|---|
| `crm_customers.csv` — satu identitas sumber | PK `crm_customer_id`; `preferred_branch_code` → branches | Identitas/kontak: `full_name`, `phone_raw`, `email_raw`; demografi: `birth_month`, `gender`, `city`; membership: `member_code`, `membership_tier`; waktu/status: `join_date`, `source_updated_at`, `status`; preferensi: `preferred_branch_code` |
| `branches.csv` — satu cabang | PK `branch_code` | `branch_name`, `city`, `region`, `active_flag`; kode generator membentuk 20 cabang pada empat wilayah |
| `catalogue_items.csv` — satu item katalog | PK `item_code` | `item_type`, `name`, `category`, `subcategory`, `list_price`, `duration_minutes`, `availability_flag`, `suitability_flags`, `approved_facts`, `status`; 160 item (100 PRODUCT dan 60 SERVICE); dua field facts/flags berupa JSON dalam sel CSV |
| `transactions.csv` — satu baris transaksi sumber, termasuk replay | PK `source_transaction_id`; `source_customer_ref` → CRM; `branch_code` → branches | Konteks: `source_system`, `channel_code`; waktu: `transaction_datetime`; akuntansi: `gross_amount`, `discount_amount`, `net_amount`, `refund_amount`, `actual_revenue`; `status` |
| `transaction_items.csv` — satu baris item transaksi | PK `source_item_id`; `source_transaction_id` → transactions; `item_code` → catalogue | `item_type`, `qty`, `unit_price`, `line_amount`; satu transaksi dapat memiliki beberapa item; replay transaksi juga memiliki salinan item dengan ID berbeda |
| `app_events.csv` — satu aktivitas aplikasi | PK `event_id`; `source_customer_id` → CRM; `item_id` → catalogue jika terisi | `event_type` (APP_OPEN/PRODUCT_VIEW/SEARCH/CART_ADD), `occurred_at`, `channel` (APP) |
| `service_cases.csv` — satu kasus layanan | PK `source_case_id`; `source_customer_ref` → CRM | `category`, `severity`, `status` (OPEN/IN_PROGRESS/RESOLVED), `opened_at`, `closed_at`, `resolution_code` |
| `consent_events.csv` — satu pencatatan tujuan/kanal | PK `source_consent_id`; `source_customer_ref` → CRM | `purpose` (MARKETING/SERVICE), `channel_code` (EMAIL/PUSH), `state` (OPT_IN/OPT_OUT/UNKNOWN), `captured_at`, `expires_at`, `capture_source` |
| `membership_events.csv` — satu kejadian kontrak membership | PK `event_id`; `source_customer_ref` → CRM; `previous_event_id` → kejadian sebelumnya pada tabel yang sama | `member_code`, `event_type` (JOIN/RENEWAL), `occurred_at`, `period_start`, `expires_at`, `membership_tier`; rantai per identitas sumber, bukan join ke truth |
| `customer_visits.csv` — satu kunjungan yang diturunkan dari transaksi POS eligible | PK `visit_id`; `source_customer_ref` → CRM; `source_transaction_id` → transactions; `branch_code` → branches | `visit_datetime`, `status` (COMPLETED); waktu dan cabang mengikuti transaksi yang dipertahankan |

**Nullability kontrak.** Field yang boleh kosong: CRM `phone_raw`, `email_raw`, `member_code`, `membership_tier`; katalog `duration_minutes`; transaksi `source_customer_ref`, `branch_code`; aplikasi `item_id`; kasus `closed_at`, `resolution_code`; membership `previous_event_id`. Field lain tidak otomatis nullable hanya karena kosong tampak masuk akal secara bisnis. `source_customer_id` pada app events dan `source_customer_ref` pada tabel lain sama-sama menunjuk `crm_customer_id`, **bukan Golden UUID**. `event_id` pada app dan membership memiliki scope tabel masing-masing. Member code/telepon/email bukan pengganti PK; khususnya shared-phone trap membuat telepon saja tidak aman untuk automatic merge.

**Semantik generasi.** CRM sengaja memuat variasi nama/kontak, missing field, duplikasi identitas dan shared-phone trap. Transaksi memakai POS/ECOM dan status COMPLETED/CANCELLED/REFUNDED/PARTIAL_REFUND. Rumusnya `net_amount = gross_amount - discount_amount`; `actual_revenue` nol untuk CANCELLED/REFUNDED, selain itu `net_amount - refund_amount`. Nilai uang sumber tidak diskalakan. Dalam `run()`, transaksi, app events, kasus dan membership dibuat dari pelanggan dasar (`source_rows[:customers]`), sedangkan consent dibuat untuk seluruh baris CRM termasuk varian. Jangan menganggap setiap varian CRM memiliki histori transaksi sendiri.

`generator/business_events.py` membentuk JOIN/RENEWAL dengan periode kontraktual 180 hari dan probabilitas renewal 0,65 sebagai **asumsi simulasi proposed**, bukan kebijakan bisnis yang disetujui. Expiry boleh melampaui akhir observasi sebagai metadata kontrak; kejadian renewal masa depan tidak diterbitkan. Kunjungan dibuat dari POS COMPLETED/PARTIAL_REFUND dengan referensi pelanggan terisi, setelah dedup ID/fingerprint; ini bukan sensor kunjungan independen dan bukan seluruh footfall toko.

### 10A.3 Manifest, truth, label dan audit

`generation_manifest.json` memuat nama/versi generator dan skema, seed, as-of, timezone, periode observasi, RNG/runtime, jumlah pelanggan laten dan varian, distribusi trajectory, metadata `tables`/`ground_truth_tables` (row count, SHA-256, schema version), serta `volumes`, `checksums_sha256` dan `ground_truth_checksums_sha256`. Manifest adalah provenance batch, bukan profil pelanggan atau approval identitas. Direktori output dan truth harus terpisah serta tidak saling bersarang.

| Truth terpisah | Field/struktur | Pemakaian yang dibatasi |
|---|---|---|
| `identity_mapping.csv` | `source_customer_id`, `golden_customer_id`, `source_system`, `identity_scenario` | Jawaban simulator untuk GOLDEN_SOURCE/DUPLICATE_VARIANT/SHARED_PHONE_TRAP; bukan mapping resolver yang boleh dipublish |
| `customer_latent_trajectories.csv` | `golden_customer_id`, `trajectory`, `observed_from`, `observed_to` | LOYAL_STABLE/DECLINING/ONE_TIME/SEASONAL/NEW/DORMANT adalah kelas laten simulasi, bukan lifecycle hasil segmentasi |
| `transaction_duplicates.csv` | `source_transaction_id`, `golden_customer_id`, `event_kind`, `duplicate_group_id` | Pembanding replay BUSINESS_TRANSACTION/DUPLICATE_BUSINESS_EVENT, bukan shortcut dedup produksi |
| `injected_campaign_effects.json` | `description`, daftar `effects` berisi campaign ID, jenis efek, awal/akhir window dan multiplier | Efek kalender sintetis Ramadan 1,75 dan liburan 1,25; bukan exposure/outcome atau bukti uplift kausal |

**Ground truth tidak boleh menjadi masukan training/Production.** UUID `golden_customer_id` milik truth tidak harus sama dengan UUID registry hasil resolver. Jangan mencocokkan string UUID lintas run untuk mengukur akurasi atau meremap churn79 ke demo100. `generator/evaluate_identity.py` membandingkan partisi dengan coverage sumber yang sama secara label-invariant, menghasilkan source count, predicted/true clusters, false-merge clusters, pair precision/recall dan false-positive/negative pairs. Evaluator ini membaca truth secara eksplisit untuk evaluasi terisolasi, bukan di jalur fitur atau serving.

`generator/audit_generated.py` adalah audit read-only atas sumber dan truth dengan indeks SQLite sementara: checksum/row count manifest, bentuk CSV/PK, relasi, waktu dan invariants data. Ini berbeda dari `BatchValidator`, yang menerima **sumber observable saja** untuk ingestion; audit truth tidak memberikan izin memasukkan truth ke batch. `generator/audit_baseline.py` merupakan utilitas audit baseline terpisah, bukan produser CSV sumber. Tidak ada audit baru yang dijalankan untuk tambahan lampiran ini.

`generator/labels.py` juga **bukan keluaran otomatis `generate.py`**: callable `make_labels` memerlukan sumber CRM, transaksi/item, visits, membership, tanggal prediksi, observation end dan output sink. Grain-nya satu identitas sumber per tanggal prediksi eligible. Kolomnya: `source_customer_ref`, `prediction_at`, `outcome_complete`, `churn90`, `retail30`, `service30`, `renewal60`, `historical_net_amount`, `future_net_amount`, `historical_refund_adjusted_net`, `future_refund_adjusted_net`. Window masa depan adalah `(prediction_at, prediction_at + N hari]`; callable mensyaratkan horizon **90 hari lengkap untuk seluruh outcome**, termasuk retail/service30 dan renewal60. Outcome tidak lengkap dibiarkan kosong, bukan negatif. Churn memakai aktivitas transaksi qualifying bernilai retained positif, kunjungan COMPLETED atau RENEWAL; retail/service30 ditentukan tipe item dan renewal60 dari event RENEWAL. Histori berakhir inklusif pada prediction time; kolom future adalah target/asesmen, **tidak boleh menjadi fitur**. Callable ini tidak boleh disamakan dengan versi label eksperimen fitted pada §5 tanpa memeriksa producer dan provenance run.

### 10A.4 Artefak lokal dan turunan bukan keluaran generator sumber

Path default bukan bukti bahwa file tersedia di clean checkout. Batch `inbound/2026-09-06`, truth `generator/ground_truth`, dan hasil development pada `artifacts/` dapat berada di penyimpanan lokal yang diabaikan Git. EDA sumber historis secara eksplisit mencatat hasil di `artifacts/eda/dev-run1`; contoh perintah dokumentasi memakai `dev-run2` agar tidak menimpa hasil lama. Contoh Golden menunjuk resolver `artifacts/identity/v11` dan output `artifacts/eda/golden-run1`; keberadaan/kelengkapan output lokal tersebut **tidak diverifikasi ulang** di sini.

Resolver menyediakan `mapping.csv`, `decisions.csv`, `review_queue.csv`, `resolution_manifest.json`, bukan `identity_mapping.csv` truth. Profil dan segmen demo100 adalah keluaran builder downstream; tidak ada `profiles.csv` atau `segments.csv` dalam sepuluh deklarasi CSV generator di atas. Artefak fitur/model/prediksi juga berasal dari pipeline masing-masing. Paket ZIP yang benar-benar diserahkan di repo dibedakan pada §4–§5 dari artefak penuh lokal; tidak dinyatakan seluruh artefak lokal ikut terkirim.

### 10A.5 Dua jalur EDA yang telah diimplementasikan

| Jalur/modul | Input dan unit analisis | Keluaran yang tersedia |
|---|---|---|
| Source EDA: `services/data/eda/cli.py` + `report.py` | Batch sumber tervalidasi, cutoff WIB; frekuensi per **identitas CRM sumber** eligible | Snapshot completeness (`phone_raw`, `email_raw`, `member_code`), status transaksi mentah, dedup/revenue, never/once/repeat, agregat bulan/cabang/kanal |
| Golden EDA: `services/data/eda/golden.py` | Batch tervalidasi + artefak resolver; recompute melalui `build_segments`, satu observasi per **Golden eligible** | Distribusi RFM, lifecycle dan distribusi numeriknya, status identitas serta breakdown frequency/revenue; agregat saja tanpa ID pelanggan/PII |

Kedua jalur menghasilkan **`summary.json`, `report.md`, `eda_manifest.json`**, memerlukan direktori output baru, memeriksa hash input sebelum/sesudah analisis, dan menulis manifest terakhir sebagai penanda selesai. Output tidak dipublish sebagai satu transaksi direktori atomik; konsumen tetap harus memeriksa manifest dan hash output. Keduanya tidak memerlukan PostgreSQL atau jaringan dan tidak membaca evaluation truth. Golden EDA memvalidasi provenance/checksum resolver dan exact source coverage, **tidak menjalankan ulang algoritma matching dan tidak membuktikan akurasi identitas**. Profil/segmen lama tidak dipercaya sebagai input; dihitung ulang dari sumber.

Perintah berikut disalin sesuai dokumentasi EDA, **untuk reproduksi oleh penerima, bukan telah dijalankan pada penambahan lampiran ini**. Sintaks multiline adalah Bash seperti sumber dokumentasi; pada PowerShell sesuaikan launcher dan line continuation tanpa mengubah argumennya. Pilih direktori output baru bila contoh sudah ada.

```bash
python3 -m services.data.eda.cli \
  --inbound inbound/2026-09-06 \
  --cutoff-at 2026-09-06T23:59:59+07:00 \
  --output-dir artifacts/eda/dev-run2

python3 -m services.data.eda.golden \
  --inbound inbound/2026-09-06 \
  --resolution artifacts/identity/v11 \
  --cutoff-at 2026-09-06T23:59:59+07:00 \
  --output-dir artifacts/eda/golden-run1
```

**Semantik metrik dan keterbatasan:**

1. Cutoff transaksi inklusif, timezone wajib `+07:00`; kejadian sesudah cutoff tidak masuk agregat. Cutoff event-time tidak membuktikan bahwa field/mapping telah tersedia pada waktu tersebut.
2. Source `raw_status_counts` dihitung sebelum dedup fingerprint; metrik transaksi lainnya sesudahnya. Fingerprint menggunakan referensi pelanggan, source system, cabang, kanal, waktu, gross, discount, net dan status, bukan transport transaction ID. Ia dapat menggabungkan dua pembelian nyata yang kebetulan identik; bukan complete cross-source event resolution.
3. Qualifying purchases ialah COMPLETED/PARTIAL_REFUND; uang EDA berupa integer `actual_revenue` IDR. Retained revenue historis bukan CLV, margin, atau incremental uplift. Refund/status belum berversi historis; nilai kini diasumsikan berlaku pada waktu transaksi sehingga belum aman untuk training point-in-time produksi.
4. Referensi pelanggan kosong tetap masuk total bisnis bulan/cabang/kanal dan total unattributed, tetapi tidak dialokasikan ke frekuensi pelanggan. `missing_reference_rows` meliputi seluruh status sesudah dedup, bukan hanya qualifying. Cabang kosong tidak otomatis berarti FK rusak; kontrak mengizinkannya, termasuk konteks ECOM.
5. Missing-field CRM mengukur seluruh **snapshot sekarang**, bukan kelengkapan historis dan bukan hanya pelanggan eligible pada cutoff. Never/once/repeat sumber memakai CRM yang `join_date`-nya sudah terjadi; varian identitas dapat memperbesar never/once. Karena grain berbeda, angka ini tidak langsung dibandingkan dengan lifecycle Golden.
6. Agregat bulanan hanya menerbitkan bulan dengan qualifying purchases; batas bulan dapat parsial. EDA historis mencakup 19 bucket kalender dalam simulasi sekitar 18 bulan; tren tidak boleh disebut pertumbuhan tanpa penyesuaian exposure/durasi.
7. Golden EDA melaporkan `count`, `missing`, `min`, `max`, P25/P50/P75 dengan interpolasi linear untuk `recency_days`, `frequency`, `monetary`, `r_score`, `f_score`, `m_score`, `tenure_days`, `transactions_60d`, `transactions_90d`, `revenue_90d`. Null recency pelanggan tanpa transaksi dikeluarkan dari kuantil, tetapi tetap dihitung sebagai missing; data kosong menghasilkan statistik null, bukan nol rekaan. RFM default menggunakan window 365 hari pada `build_segments`; jangan samakan frequency/monetary window dengan lifetime profile §4.
8. Golden juga memberi lifecycle counts, versi aturan dan statistik numerik, serta status identitas dengan distribusi/total purchase frequency dan retained revenue. PROVISIONAL/REVIEW_REQUIRED berasal dari resolver, bukan adjudication atau izin targeting. Kedua laporan menetapkan `training_ready: false`.
9. **Drift versi dokumentasi:** `eda_golden_v1.md` menyebut `lifecycle-proposed-1.0` sebagai versi historis. Kode `golden.py` mengimpor `RULE_VERSION` dari `segmentation/snapshot.py`, yang saat inspeksi bernilai **`lifecycle-proposed-1.2-christ-new-lifetime-guard`**. Run baru harus membaca versi pada summary/manifest dan provenance kode, tidak menyalin nama versi lama. Perubahan aturan dapat mengubah distribusi; angka lifecycle historis tidak otomatis berlaku untuk run baru.

### 10A.6 Hasil EDA sumber historis dataset penuh — bukan demo100

Angka berikut **dikutip dari `docs/moses_data_ai/eda_development_v1.md`, bagian “Executed full existing dataset (no regeneration)”**, pada cutoff `2026-09-06T23:59:59+07:00`. Tidak dihitung ulang, tidak mengonfirmasi kondisi filesystem/DB sekarang, dan bukan KPI Production.

| Metrik historis | Nilai |
|---|---:|
| Baris transaksi teramati | 444.011 |
| Replay fingerprint dibuang | 4.506 |
| Transaksi tersisa setelah dedup | 439.505 |
| Qualifying purchases | 421.859 |
| Retained revenue | 696.643.476.095 IDR |
| Baris tanpa referensi pelanggan setelah dedup | 13.197 |
| Qualifying purchases tidak teratribusi | 12.701 |
| Retained revenue tidak teratribusi | 20.878.101.160 IDR |
| Identitas sumber never / once / repeat | 13.881 / 11.486 / 35.633 |
| Total identitas sumber pada distribusi tersebut | 61.000 |

Lampiran ini tidak menambahkan angka missing-field, kuantil Golden, lifecycle count atau hasil audit identity yang belum dibuktikan artefak run-nya. Implementasi statistik Golden tersedia, tetapi hasil run baru dan perbandingan lintas versi masih harus disertakan oleh penerima bila dibutuhkan sebagai bukti akademik. **Plot/grafik EDA tidak dihasilkan oleh tiga modul EDA yang diperiksa**; output yang tersedia berupa JSON/Markdown/manifest. Catatan future scope pada EDA sumber lama mengenai RFM/identity-review tidak berarti modul Golden belum ada: sebagian sudah ditangani `golden.py`, sedangkan plots, adjudikasi identitas dan interpretasi bisnis data nyata tetap tidak diklaim selesai.

### 10A.7 Referensi dan batas kelengkapan lampiran

Referensi teknis yang diperiksa untuk bagian ini:

- `generator/generate.py` — deklarasi 10 CSV, 3 CSV truth, JSON efek, manifest, scope ID dan default runtime.
- `generator/business_events.py` dan `generator/labels.py` — derivasi visits/membership serta label observable, horizon dan leakage boundary.
- `generator/audit_generated.py` dan `generator/evaluate_identity.py` — pemisahan audit sintetis dan evaluasi partisi; keduanya bukan EDA produksi.
- `services/data/ingestion/contracts.py` — field, PK, FK, nullable, enum dan schema 2.0.0.
- `services/data/eda/cli.py`, `report.py`, `golden.py` dan `services/data/segmentation/snapshot.py` — output/metrik aktual dan versi lifecycle runtime.
- `docs/moses_data_ai/generator_business_decisions.md` — asumsi proposed, akuntansi refund, determinisme dan batas klaim kampanye.
- `docs/moses_data_ai/eda_development_v1.md` dan `eda_golden_v1.md` — perintah, semantik, hasil historis dan batas analisis.
- `docs/moses_data_ai/GENERATOR_DEMO100_COMPARISON.md` dan `SYNTHETIC_DATA_PACKAGE_HANDOFF_2026-12-03.md` — acuan paket kecil yang tetap terpisah dari dataset penuh.

Dengan demikian, cakupan lampiran adalah **seluruh tabel sumber yang dideklarasikan generator schema 2.0.0, struktur truth yang dideklarasikan, dan kedua jalur EDA yang diperiksa**, bukan seluruh struktur internal setiap modul Data & AI atau seluruh eksperimen di repository. Yang belum ditutup: arsip output EDA lengkap beserta hash/commit untuk penilaian, verifikasi angka Golden pada versi lifecycle kini, plot, versi historis refund/status/identitas, serta validasi pada data operasional. Tidak ada regenerasi, tes, eksperimen, query DB, akses jaringan, perubahan kredensial atau commit dilakukan untuk tambahan ini.

## 11. Pernyataan penyerahan

Moses menyerahkan implementasi dan artefak Data & AI yang tercatat di atas sebagai hasil tugas proyek, beserta nilai acuan, prosedur verifikasi, dan batas pemakaiannya. Data dan model tidak dimanipulasi agar dashboard tampak lengkap. Pekerjaan platform, integrasi bisnis, review independen, UAT resmi, dan acceptance Production yang belum terbukti tetap dinyatakan terbuka.

**Disusun untuk:** Moses — Data & AI/ML.  
**Identitas akademik:** nama lengkap dan NIM perlu dilengkapi pemilik.  
**Persetujuan/tanda tangan:** belum dicatat; dokumen ini tidak bertindak sebagai approval mentor, reviewer, atau pemilik Production.
