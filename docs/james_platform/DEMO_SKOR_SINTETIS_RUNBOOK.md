# Runbook platform — demo skor sintetis

**Basis pemeriksaan:** `main` commit `4cceb79` (30 November 2026).  
**Status:** persiapan repo selesai sebagian; deploy bersama, provisioning akun/data, impor, dan bukti demo belum dijalankan.

Data demo harus diberi label **SINTETIS, bukan hasil model**. Jangan memasukkan skor contoh sebagai keluaran model riil, menulis UAT lulus sebelum diuji, atau memberi izin pada run di luar demo sintetis.

## Yang tersedia di repo

- `migrations/versions/0027_prediction_usage_authorization.py` ada. API pada Compose menjalankan `alembic upgrade head` saat startup; ini belum membuktikan migrasi sudah berjalan pada database bersama.
- `.env.example` sudah mendefinisikan `PREDICTION_IMPORT_HOST_DIR=./inbound/prediction-import` dan `PREDICTION_IMPORT_ROOT=/var/lib/vteki/prediction-import`.
- Worker membaca bind mount secara read-only. Pengunggah artefak harus bisa menulis ke direktori host; worker tidak perlu hak tulis.
- Skrip demo satu-jalan Moses sudah tersedia di `scripts/demo_synthetic_score_flow.py`; ia memanggil API dan menyimpan bukti JSON ke file keluaran. Semua respons harus diperiksa, karena skrip tetap mencatat status gagal apa adanya.
- Job impor worker juga tersedia lewat `POST /model-predictions/runs/import-jobs`; ia hanya menyimpan skor sebagai `pending_review`. Izin pakai terpisah dan harus diberikan oleh admin setelah review independen.
- Catatan cakupan: skrip demo satu-jalan saat ini mengirim artefak melalui `POST /model-predictions/runs/import` (endpoint API sinkron), bukan job worker berbasis file. Jadi keberhasilan skrip itu sendiri tidak membuktikan pembacaan file di `PREDICTION_IMPORT_ROOT` atau eksekusi worker `prediction_import`.

## Persiapan host bersama

1. Clone/checkout `main` yang sudah disetujui CI. Pasang Docker Engine dan Docker Compose v2.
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

## Jalur demo setelah artefak Moses tersedia

1. Siapkan `demo_customers.json` dengan Golden ID dan customer ID A/B/C dari lingkungan bersama. Pastikan data tiap customer memang berstatus `APPROVED` dan merupakan data sintetis berlabel.
2. Jalankan `scripts/demo_synthetic_score_flow.py` mengikuti [`DEMO_JALAN_B_RUNBOOK.md`](../moses_data_ai/DEMO_JALAN_B_RUNBOOK.md), dengan akun author, reviewer, dan decider yang berbeda. Simpan output JSON di lokasi bukti yang tidak dikomit ke repo.
3. Periksa tiap status HTTP dan respons; jangan menafsirkan keluaran gagal sebagai lulus. Catat `run_id`, status review/izin, dan correlation ID dari respons.
4. James Marvin melakukan review independen dengan catatan `sintetis, evaluasi demo`; Christ memberi lalu mencabut izin hanya pada run sintetis tersebut.
5. Evaluasi NBA untuk A/B/C dan setelah pencabutan izin. Simpan respons serta tampilan UI apa adanya; skor A harus berhenti dipakai setelah izin dicabut.
6. Simpan screenshot/log setiap langkah, termasuk error. Isi hasil aktual UAT hanya setelah langkah benar-benar dijalankan.

## Status prasyarat pada checkout saat runbook dibuat

- Tidak ada `.env` lokal, server bersama, URL deploy, atau kredensial admin yang tersedia untuk sesi ini.
- Direktori impor lokal `inbound/prediction-import` telah dibuat dan uji tulis lokal berhasil; direktori itu di-ignore Git dan bukan bukti izin tulis pada server. Artefak Moses belum tersedia pada checkout.
- Docker Compose dapat memvalidasi konfigurasi dengan `.env.example`, tetapi Docker Engine tidak berjalan pada mesin ini. `alembic` juga tidak terpasang pada Python lokal sesi ini.
- Skrip satu-jalan Moses kini tersedia di `scripts/demo_synthetic_score_flow.py`, tetapi butuh tiga akun, tiga customer/Golden ID yang disetujui, URL API, dan password dari secret manager.
- Karena prasyarat tersebut belum ada, akun, customer/Golden ID, migrasi PostgreSQL bersama, run impor, UAT, URL deploy, dan bukti demo belum dinyatakan selesai.
