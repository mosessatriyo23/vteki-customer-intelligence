# Runbook platform — demo skor sintetis

**Status implementasi:** revisi UI permission dan skrip/evidence tersedia di checkout kerja; deployment, provisioning akun/data, demo bersama, UAT resmi, dan evidence runtime tetap **belum diverifikasi**. Periksa branch dan commit aktual sebelum menjalankan panduan ini.

Data demo harus diberi label **SINTETIS, bukan hasil model**. Jangan memasukkan skor contoh sebagai keluaran model riil, menulis UAT lulus sebelum diuji, atau memberi izin pada run di luar demo sintetis.

## Yang tersedia di repo

- `migrations/versions/0027_prediction_usage_authorization.py` ada. API pada Compose menjalankan `alembic upgrade head` saat startup; ini belum membuktikan migrasi sudah berjalan pada database bersama.
- `.env.example` sudah mendefinisikan `PREDICTION_IMPORT_HOST_DIR=./inbound/prediction-import` dan `PREDICTION_IMPORT_ROOT=/var/lib/vteki/prediction-import`.
- Worker membaca bind mount secara read-only. Pengunggah artefak harus bisa menulis ke direktori host; worker tidak perlu hak tulis.
- Skrip demo satu-jalan Moses sudah tersedia di `scripts/demo_synthetic_score_flow.py`; ia memanggil API dan menyimpan bukti JSON ke file keluaran. Semua respons harus diperiksa, karena skrip tetap mencatat status gagal apa adanya.
- Skrip tersebut membangkitkan artefak sintetisnya sendiri. Ia tidak membutuhkan output model Moses riil dan tidak menguji import file melalui worker.
- Job impor worker juga tersedia lewat `POST /model-predictions/runs/import-jobs`; ia hanya menyimpan skor sebagai `pending_review`. Izin pakai terpisah dan harus diberikan oleh admin setelah review independen.
- Catatan cakupan: skrip demo satu-jalan saat ini mengirim artefak melalui `POST /model-predictions/runs/import` (endpoint API sinkron), bukan job worker berbasis file. Jadi keberhasilan skrip itu sendiri tidak membuktikan pembacaan file di `PREDICTION_IMPORT_ROOT` atau eksekusi worker `prediction_import`.
- Panel **Review model Moses** menampilkan label sintetis, run/review/permission status, actor dan catatan yang dikembalikan API. Admin dapat grant/revoke setelah konfirmasi; analyst tidak mendapat kontrol tersebut. Response server, bukan optimistic UI, memperbarui status.
- Skrip menggunakan satu `X-Correlation-ID`, memeriksa response header, menyimpan expected/actual result, skip/failure, serta memanggil endpoint reconstruction. ID sama tidak menjamin trace lengkap; cek daftar audit event yang benar-benar dikembalikan.

## Persiapan host bersama

1. Gunakan checkout rilis yang telah disetujui CI dan catat branch/SHA-nya; jangan berpindah branch atau sinkronkan repository ketika ada perubahan lokal yang harus dipertahankan. Pasang Docker Engine dan Docker Compose v2.
2. Salin `.env.example` menjadi `.env`, lalu isi password database dan bootstrap admin yang kuat, unik, dan disimpan di secret manager. Jangan commit `.env`.
3. Buat direktori host impor dan beri akses tulis hanya kepada operator/pengunggah artefak:

   ```sh
   install -d -m 0750 ./inbound/prediction-import
   ```

   Pastikan nilai `PREDICTION_IMPORT_HOST_DIR` dan `PREDICTION_IMPORT_ROOT` di `.env` cocok dengan mount Compose.
4. Port PostgreSQL pada `.env.example` dibatasi ke loopback (`127.0.0.1:5432`). Pertahankan pembatasan itu atau gunakan firewall setara; jangan paparkan database ke internet. Paparkan web/API lewat HTTPS dan reverse proxy yang sesuai.
5. Validasi dan jalankan stack:

   ```sh
   docker compose config -q
   docker compose up -d --build
   docker compose ps
   docker compose exec -T api alembic current
   docker compose exec -T api alembic heads
   ```

   Catat hasil migrasi. Versi `current` harus sama dengan head pada checkout rilis dan mencakup `0027_prediction_usage_authorization`.

## Akun dan data demo

Buat tiga akun berbeda melalui admin yang aman:

| Persona | Role aplikasi | Batas penggunaan |
|---|---|---|
| Moses | `analyst` (atau `admin` bila memang diperlukan) | pengunggah dan pembuat model sintetis |
| James Marvin | `analyst` | reviewer independen; tidak boleh sama dengan pengunggah/pembuat |
| Christ | `admin` | pemberi dan pencabut izin penggunaan |

Gunakan password terpisah melalui mekanisme secret yang disetujui; jangan tulis password di log atau dokumen bukti.

Buat `SINTETIS-A`, `SINTETIS-B`, dan `SINTETIS-C` hanya melalui proses identitas yang tercatat. Pastikan masing-masing customer terhubung ke Golden ID yang **tepat** dan berstatus `APPROVED`; jangan mengubah tabel langsung untuk melewati review/pemetaan. Simpan bukti ID customer, Golden ID, status, dan audit event tanpa mencatat kredensial.

## Jalur demo sintetis melalui API

1. Siapkan `demo_customers.json` dengan Golden ID dan customer ID A/B/C dari lingkungan bersama. Pastikan data tiap customer memang sintetis, berstatus `APPROVED`, dan mapping-nya exact. Skrip membuat skor sintetis sendiri.
2. Jalankan `scripts/demo_synthetic_score_flow.py` mengikuti [`DEMO_JALAN_B_RUNBOOK.md`](../moses_data_ai/DEMO_JALAN_B_RUNBOOK.md), dengan akun author, reviewer, dan decider yang berbeda. Simpan output JSON di lokasi bukti yang tidak dikomit ke repo.
3. Periksa tiap status HTTP, expected/actual validation, `correlation_status`, dan hasil reconstruction. Jangan menafsirkan `COMPLETED_WITH_ISSUES`, `BLOCKED`, skipped, atau error sebagai lulus.
4. Untuk menunjukkan UI, buka run yang sama pada **Review model Moses**. Reviewer independen mencatat review; admin memeriksa model author, menulis catatan, lalu grant. Setelah evaluasi, admin mencabut izin dan jalankan reevaluasi. UI hanya menyatakan revoke tersimpan; hasil reevaluasi menjadi bukti perilaku NBA berikutnya.
5. Simpan JSON keluaran dan screenshot/log yang memang dihasilkan. Jangan menyimpan token/password. Isi hasil aktual UAT hanya setelah langkah benar-benar dijalankan.
6. Telusuri `/governance/reconstruct/{correlation_id}`. Cocokkan run ID, aktor, event, status response, dan correlation ID; tulis event yang tidak muncul sebagai gap evidence.

## Status prasyarat pada checkout saat runbook dibuat

- Keberadaan `.env` lokal bukan bukti konfigurasi valid atau deployment; jangan salin isinya ke log/evidence. Endpoint bersama, migration `current`, akun, customer/Golden ID, dan izin runtime harus diverifikasi secara terpisah.
- Folder `inbound/prediction-import` yang kosong atau writable di lokal bukan bukti bahwa file tersedia atau worker dapat mengimpornya pada host bersama.
- Belum ada bukti runtime di dokumen ini bahwa akun, customer/Golden ID, migration PostgreSQL bersama, run impor, UAT, deployment URL, atau hasil demo telah selesai.
- Unit/integration tests yang memakai TestClient dan SQLite in-memory bukan bukti deployment PostgreSQL atau UAT UI. Simpan hasil CI dan browser test yang benar-benar dijalankan secara terpisah.
