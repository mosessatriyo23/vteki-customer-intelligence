# Panduan Pengguna — VTEKI Customer Intelligence

Dokumen ini menjelaskan fungsi aktual website **VTEKI Customer Intelligence**, peran pengguna, menu dashboard, alur kerja bisnis, serta arti pesan error berdasarkan implementasi nyata pada repository.

---

## 1. Website Ini Digunakan Untuk Apa?

**VTEKI Customer Intelligence** adalah platform analitik pelanggan dan tata kelola keputusan (*Enterprise Customer Intelligence*) untuk membantu tim bisnis dan analitik:

1. **Mengintegrasikan dan menyatukan profil pelanggan** (*Customer 360* & *Golden Customer*) dari data CRM/transaksi sumber dengan pelacakan asal data (*provenance*).
2. **Menyelesaikan kecocokan identitas pelanggan** (*Identity Resolution*) secara manual dan teraudit agar identitas yang belum terverifikasi tidak digabung otomatis.
3. **Memahami segmen pelanggan** menggunakan aturan *RFM* dan *Lifecycle* yang transparan.
4. **Meninjau dan mengatur izin penggunaan hasil model ML** (*Churn Prediction*, *CLV*, *Propensity*) secara *fail-closed* — hasil model **tidak** dipakai untuk keputusan operasional sebelum ditinjau dan diberi izin penggunaan oleh **Admin**.
5. **Mengevaluasi rekomendasi Next-Best-Action (NBA)** dengan mematuhi aturan *consent*, *fatigue*, dan *suppression*.
6. **Merancang, menyetujui, dan mensimulasikan kampanye** (*Campaign Management* + *Personalized Nudge* berbasis template) dengan kontrol pemisahan tugas (*dual control*: pembuat kampanye tidak dapat menyetujui kampanyenya sendiri) dan hanya pada kanal simulator (`*_sim`).
7. **Memantau proyeksi pendapatan baseline 1–3 bulan** (*Revenue Forecasting*), stabilitas model (*drift*), status pipeline, dan jejak audit (*Audit Trail*).

---

## 2. Siapa Saja Pengguna Website & Hak Aksesnya (RBAC)

Sistem memiliki **4 peran resmi** (`core.roles`) yang ditegakkan pada API backend maupun tampilan UI:

| Peran | Tanggung Jawab Utama | Hak Akses Utama | Batasan Penting |
|---|---|---|---|
| **Admin** (`admin`) | Pengelola sistem, keamanan, audit, dan pemberi izin penggunaan model | Semua menu, kelola pengguna (`/auth/users`), tinjau & **setujui/cabut izin penggunaan model**, setujui kampanye pihak lain, rekonstruksi jejak audit, proyeksi pendapatan | Tidak boleh menyetujui kampanye yang dibuatnya sendiri (FRD §4); persetujuan model tetap mengikuti aturan *separation of duties* |
| **Analyst** (`analyst`) | Analis data & ilmuwan data | Dashboard, Customer 360 (termasuk skor Churn/CLV/Propensity jika model disetujui), Keputusan NBA, Tinjau Hasil Model (impor & review), Proyeksi Pendapatan, Pemantauan & Rekonstruksi Audit | Tidak bisa memberi/mencabut izin penggunaan model (`usage_approved`), tidak bisa mengelola user, tidak bisa menyetujui kampanye |
| **Operator** (`operator`) | Operasional pelanggan / CS / RM | Dashboard ringkas, Customer 360 (tanpa skor ML), **Cek Kecocokan Identitas** (buat & selesaikan review), pencatatan drift/monitoring operasional | Tidak memiliki akses ke Proyeksi Pendapatan (HTTP 403, 0 panggilan API), tidak melihat skor ML, tidak bisa menyetujui kampanye atau model |
| **Campaign Manager** (`campaign_manager`) | Pengelola kampanye pemasaran | Dashboard, Customer 360 (tanpa skor ML), **Studio Kampanye & Persetujuan** (buat draf, draf nudge template, ajukan approval, setujui kampanye pihak lain, jalankan simulasi), Keputusan NBA (override), Proyeksi Pendapatan | Tidak bisa menyetujui kampanye yang dibuatnya sendiri (HTTP 403), tidak melihat skor ML, tidak bisa menyetujui penggunaan model |

---

## 3. Cara Login ke Website

1. Buka alamat website aplikasi (misalnya deployment staging/demo atau `http://localhost` pada Docker lokal).
2. Pada halaman **Masuk ke platform**, masukkan **Email** dan **Password** akun resmi sesuai peran Anda.
3. Klik tombol **Masuk**.
4. Sistem memverifikasi kredensial melalui `POST /api/auth/login` (bcrypt + JWT HS256, masa berlaku token default 30 menit).
5. Jika gagal login berulang kali (5 kali dalam 60 detik), sistem menerapkan penguncian sementara 60 detik (*rate limiting*) demi keamanan — bukan penguncian permanen.
6. Bila sesi berakhir (HTTP 401), sistem otomatis menghapus token lokal dan mengarahkan Anda kembali ke halaman login.

> **Keamanan Kredensial:** Password akun demo/staging tidak disimpan di repository dan harus diperoleh dari pemilik proyek/administrator melalui jalur privat yang aman.

---

## 4. Fungsi Setiap Menu Dashboard

| Menu | Route | Fungsi Utama |
|---|---|---|
| **Ringkasan (Dashboard)** | `/` | Menampilkan ringkasan KPI pelanggan (CRM & Golden), status sistem, ringkasan kampanye, dan **Dashboard Proyeksi Pendapatan Baseline 1–3 Bulan** (KPI ringkasan, grafik *Tren Aktual vs Proyeksi*, grafik batang *Rincian Pendapatan Bulanan & Proyeksi*, perbandingan MAE backtest, metodologi, dan keterbatasan). |
| **Customer 360** | `/customers` | Menampilkan daftar **Golden Customer** (sumber primer berlabel batch & status `APPROVED`/`PROVISIONAL`) dan tab **Data CRM** (`core.customers`), lengkap dengan pencarian, filter segmen, paginasi server, ekspor CSV, detail profil, riwayat transaksi/kunjungan/perpanjangan, segmen RFM/Lifecycle, provenance data, serta skor Churn/CLV/Propensity (khusus Admin & Analyst bila model sudah disetujui). |
| **Studio Kampanye & Persetujuan** | `/campaigns` | Membuat draf kampanye (`email_sim`, `sms_sim`, `push_sim`, `whatsapp_sim`), membuat draf *Personalized Nudge* dari template tervalidasi consent, mengajukan persetujuan (`Draft → PendingApproval`), menyetujui/menolak oleh pihak lain yang berwenang (`PendingApproval → Approved/Rejected`), dan menjalankan simulasi kampanye melalui antrean worker (`Approved → Active`). |
| **Cek Kecocokan Identitas** | `/identity-reviews` | Meninjau kasus kecocokan identitas pelanggan yang ditandai untuk review manual, lalu menyetujui (`approved`) atau menolak (`rejected`) beserta catatan peninjau yang masuk jejak audit. |
| **Keputusan NBA** | `/decisions` | Melihat daftar rekomendasi *Next-Best-Action* per pelanggan, mengevaluasi rekomendasi baru (`POST /decisions/next-best-actions/evaluate`), melihat alasan `NO_ACTION` secara transparan, serta melakukan *human override* dengan alasan tercatat. |
| **Pemantauan & Riwayat Aktivitas** | `/monitoring` | Memantau metrik drift model, pengukuran kampanye (`AWAITING_OUTCOMES` bila outcome belum ada), status pipeline, 100 aktivitas audit terakhir (dengan kotak *"Cari aktivitas atau ID jejak"*), serta rekonstruksi jejak keputusan berbasis `correlation_id`. |
| **Tinjau Hasil Model** | `/models` | Mengimpor paket prediksi (`contract_manifest.json` + `records.jsonl`), memeriksa metadata/kontrak/catatan review, melakukan peninjauan (*reviewed*/*rejected*), dan — khusus **Admin** — memberikan atau mencabut izin penggunaan model (*usage approval*). |
| **Tata Kelola (Akses & Riwayat)** | `/governance` | Pengelolaan pengguna/peran (Admin), pemeriksaan kebijakan keamanan sistem, dan jejak audit tata kelola. |

---

## 5. Panduan Alur Kerja Utama

### A. Membaca Data Pelanggan & Segmentasi (Customer 360)
- Buka menu **Customer 360**.
- Perhatikan **label batch** dan **status identitas** (`APPROVED` dibaca langsung dari `identity.golden_customers`, bukan status lama di snapshot).
- Kolom **Lifecycle** dan **RFM** berasal dari segmentasi berbasis aturan (*rule-based*), bukan tebakan model.
- Jika nilai pendapatan atau skor tidak tersedia, sistem menampilkan **"Belum tersedia"** (bukan `Rp 0`).

### B. Membaca Proyeksi Pendapatan (Revenue Forecasting)
- Tersedia di halaman **Ringkasan (Dashboard)** bagi peran `admin`, `analyst`, dan `campaign_manager`.
- Setiap proyeksi berlabel **`FORECAST_ESTIMATE`** dengan keterangan *"Pendapatan, bukan laba. Ramalan indikatif atas data sintetis, bukan komitmen."*
- **Grafik Tren Aktual vs Proyeksi**: Garis solid Navy (`#051c2c`) = pendapatan bulanan lengkap teramati; lingkaran Amber = bulan parsial (tidak dipakai sebagai input); garis putus-putus Electric Blue (`#2251ff`) = proyeksi 1–3 bulan; pita Teal (`#0e7c86`) = rentang galat backtest.
- **Grafik Rincian Bulanan**: Tanda `–` berarti tidak ada data (bukan nol).
- Proyeksi per segmen dan skenario dampak kampanye ditandai secara jujur sebagai **"Belum tersedia"**.

### C. Meninjau & Menyetujui Hasil Model (Model Governance)
1. **Analyst** atau **Admin** membuka **Tinjau Hasil Model** untuk memeriksa run prediksi dan mencatat hasil review (`reviewed` atau `rejected`).
2. Banner tata kelola menegaskan: *"Hasil model baru dipakai untuk rekomendasi setelah admin memberi izin."*
3. Hanya **Admin** yang dapat memberikan atau mencabut izin penggunaan (`POST /model-predictions/runs/{run_id}/usage`).
4. Sistem menolak persetujuan oleh non-Admin (HTTP 403) dan menjaga aturan *separation of duties* (`model_author` tidak boleh sama dengan pemberi izin/peninjau independen).

### D. Mengelola Kampanye & Simulasi
1. **Campaign Manager** atau **Admin** membuat kampanye baru pada **Studio Kampanye & Persetujuan** (hanya kanal simulator `*_sim`; kanal non-simulator seperti `email` ditolak HTTP 422).
2. Buat draf pesan nudge berbasis template (otomatis memeriksa consent *fail-closed*).
3. Klik **Ajukan Approval** (`Draft → Menunggu persetujuan`).
4. **Pengguna berwenang lain** (bukan pembuat kampanye — tombol **Setujui** dinonaktifkan bagi pembuat dan ditolak HTTP 403 di backend) menyetujui kampanye.
5. Klik **Jalankan Simulasi** untuk memasukkan pekerjaan ke antrean worker (`BatchJob`). Tidak ada pesan eksternal nyata yang dikirim ke pelanggan.

---

## 6. Arti Pesan Error & Cara Mengatasinya

| Pesan di Layar | Penyebab | Tindakan yang Disarankan |
|---|---|---|
| `Sebagian data belum dapat dimuat (Golden Customer, monitoring). Bagian lain tetap ditampilkan.` | Satu atau lebih endpoint gagal dimuat sementara, sedangkan bagian lain berhasil. | Tetap gunakan bagian yang sudah tampil, lalu klik tombol retry spesifik (mis. **Coba Lagi Golden Customer**, **Coba Lagi Keputusan NBA**, **Coba Lagi Data Model**, **Coba Lagi Monitoring**). |
| `Seluruh data dashboard belum dapat dimuat...` | Semua endpoint inti gagal (jaringan terputus atau layanan API sedang tidak aktif). | Periksa koneksi internet/layanan API, lalu muat ulang halaman. |
| `Layanan database sementara sibuk saat memuat proyeksi (HTTP 503). Silakan coba lagi.` | Database sedang mengalami beban puncak atau sedang bangun dari *cold start* (Neon Serverless). | Tunggu 2–5 detik lalu klik **Coba Lagi Proyeksi**. |
| `Waktu permintaan proyeksi habis (HTTP 408)...` / `Permintaan melebihi batas waktu klien...` | Respon server melebihi batas waktu tunggu klien/serverless. | Klik **Coba Lagi Proyeksi**; jika terjadi berulang pada staging, periksa status Neon & batas eksekusi serverless. |
| `Peran Anda tidak memiliki akses...` (HTTP 403) | Akun Anda tidak memiliki izin RBAC untuk fitur tersebut (mis. Operator membuka proyeksi, atau pembuat kampanye mencoba menyetujui kampanyenya sendiri). | Ini perilaku keamanan normal. Minta pengguna dengan peran berwenang (mis. Admin / Approver lain) menyelesaikan tindakan tersebut. |
| `Sesi berakhir. Silakan masuk kembali.` (HTTP 401) | Token JWT telah kedaluwarsa (default 30 menit). | Login kembali melalui halaman **Masuk ke platform**. |
| `AWAITING_OUTCOMES` / `Belum tersedia` | Data outcome kampanye nyata, proyeksi per segmen, atau skor model yang disetujui memang belum ada di database. | Bukan bug tampilan — sistem sengaja tidak menampilkan angka rekaan atau `Rp 0`. |

---

## 7. Checklist Business UAT (10 Skenario — Menunggu Eksekusi Penguji Independen)

> **Status UAT Independen**: `NOT VERIFIED` (`0/10` dieksekusi oleh penguji bisnis non-developer). Lembar ini disiapkan untuk diisi langsung oleh penguji independen.

| ID | Skenario & Tujuan | Role | Langkah Singkat | Expected Result | Status |
|---|---|---|---|---|---|
| UAT-01 | Login & kontrol akses 4 role | Admin, Analyst, Operator, CM | Login masing-masing role dan buka menu utama | Menu & API sesuai matriks RBAC; Operator ditolak (403) pada Proyeksi | `NOT VERIFIED` |
| UAT-02 | Verifikasi Customer 360 & provenance | Analyst / Operator | Buka `/customers`, periksa label batch, status `APPROVED`, pencarian, dan ekspor CSV | Data tampil dari API, status identitas sesuai `identity.golden_customers`, CSV konsisten | `NOT VERIFIED` |
| UAT-03 | Segmentasi RFM & Lifecycle | Analyst | Filter segmen di Customer 360 dan buka profil pelanggan | Label Lifecycle & RFM tampil jelas sebagai aturan (*rule-based*) | `NOT VERIFIED` |
| UAT-04 | Cek Kecocokan Identitas | Operator | Buka `/identity-reviews`, tinjau kasus, beri keputusan & catatan | Status berubah dan tercatat pada jejak audit | `NOT VERIFIED` |
| UAT-05 | Tinjau Hasil Model (Review) | Analyst | Buka `/models`, periksa manifest, records, dan simpan review | Review tersimpan; tombol persetujuan penggunaan tidak aktif untuk Analyst | `NOT VERIFIED` |
| UAT-06 | Persetujuan Penggunaan Model (Admin) | Admin | Berikan/cabut izin penggunaan model pada run yang telah direview | Hanya Admin yang dapat menyetujui/mencabut; tercatat di audit | `NOT VERIFIED` |
| UAT-07 | Evaluasi Keputusan NBA & Override | Analyst / CM | Buka `/decisions`, evaluasi pelanggan, periksa `NO_ACTION` atau lakukan override | Hasil engine tampil jujur tanpa skor palsu; override mencatat alasan | `NOT VERIFIED` |
| UAT-08 | Alur Kampanye Dual-Control & Nudge | Campaign Manager + Admin | CM buat kampanye `*_sim` + draf nudge → Ajukan Approval → verifikasi CM tidak bisa self-approve → Admin menyetujui | Self-approval ditolak (tombol nonaktif & 403); Admin berhasil menyetujui | `NOT VERIFIED` |
| UAT-09 | Dashboard Proyeksi Pendapatan & Grafik | Analyst / Admin | Buka `/`, periksa 4 KPI, grafik tren, grafik batang, tabel backtest di desktop & mobile | Kedua grafik tampil utuh, label `FORECAST_ESTIMATE` jelas, tanpa `Rp 0` palsu | `NOT VERIFIED` |
| UAT-10 | Pemantauan, Audit & Partial Recovery | Admin | Buka `/monitoring`, cari aktivitas/ID jejak, dan uji rekonstruksi `correlation_id` | 100 aktivitas terakhir & jejak keputusan tampil utuh tanpa kebocoran secret | `NOT VERIFIED` |
