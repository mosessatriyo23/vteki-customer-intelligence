# Serah terima ke Christ — kekurangan modul per 9 Des 2026

Disusun atas permintaan Moses (pemilik proyek). Dokumen ini **tidak berisi password,
URL database, atau rahasia lain**.

**Pembagian kerja:**
- **Christ:** melengkapi kekurangan modul pada tabel kelengkapan 16 modul (bagian C).
- **Moses:** integrasi database dan web — Neon, Vercel, env, deploy, pemuatan data, dan
  refresh skor (bagian D). Christ tidak perlu mengubah database atau pengaturan Vercel.

> Sebagian temuan reviewer (prediction run 0, forecast 404, hanya 1 akun) tidak cocok dengan
> keadaan setelah 9 Des 2026. **Verifikasi ulang setiap temuan sebelum mengerjakannya.**

## A. Kondisi saat ini

- `main` ada di `d4f4c48`. PR yang sudah di-merge:
  - #119: Customer 360 dari data generator.
  - #121: revenue forecast.
  - #122: skor di Customer 360, draf nudge, alasan NBA dan attribution.
  - #123: batch generator 5 Des, grant per kolom tanpa PII, migrasi 0029.
  - #125: saklar mode demo di Production.
- Web yang dikumpulkan: `https://vteki-customer-intelligence-three.vercel.app`.
  Database aktif `vteki_demo1205` (batch generator `15997278…`, tanggal akhir 2026-12-05,
  100 pelanggan, 862 transaksi).
- Run model #1: *reviewed* dan *usage approved*. Skor churn, propensity, dan CLV tersedia untuk
  100 pelanggan, tetapi hanya untuk admin dan analyst.
- 4 akun role. Passwordnya dikirim Moses lewat jalur privat.
- Setiap merge ke `main` otomatis men-deploy staging. Merge hanya setelah semua CI hijau dan
  Moses menyetujui.

## B. Aturan proyek

1. **Data:** hanya data dari generator Moses.
   - Tidak boleh ada data karangan, fixture, placeholder, atau skor hardcode.
   - `scripts/seed_demo_approved_model.py` dan `scripts/demo_synthetic_score_flow.py` tidak boleh dipakai.
   - Ground truth generator (trajektori, `injected_campaign_effects`) tidak boleh dipakai sebagai
     fitur, label, atau hasil.
2. **File beku:** jangan mengedit `services/decision/nba/serving.py`, `score_contract.py`,
   `lifecycle()`, `AIScores`, atau `contracts/INTG-v1.0`.
3. **Kejujuran:**
   - "UAT 14/14" yang lama hanya dry run lokal, bukan UAT.
   - Review dan izin pakai run #1 dilakukan oleh agen atas instruksi Moses, **bukan review
     independen**.
4. **Production milik James:** jangan disentuh.
5. **Tes:** setiap perubahan disertai tes, dan mock di tes harus diturunkan dari ZIP generator
   (`web/e2e/generatorZip.ts`), bukan angka karangan.

## C. Tugas Christ: kekurangan per modul

Status "Sekarang" adalah keadaan setelah PR #119–#125.

| Modul | Catatan mentor | Sekarang | Yang masih kurang (tugas Christ) |
|---|---|---|---|
| Customer Data Integration | PostgreSQL, worker impor | Data dimuat lewat script | Belum ada endpoint/UI status ingest dan kualitas data (FRD langkah 1; reviewer mendapat 404). Tampilkan hasil ingest per batch (jumlah baris, validasi, checksum) dari tabel `stg.ingestion_batches` dan sejenisnya. |
| Identity Resolution | Golden dan review identitas | 100 Golden disetujui lewat koneksi owner DB (diaudit) | (1) Belum ada endpoint/UI untuk menyetujui identitas Golden. (2) Antrean review identitas kosong, padahal FRD meminta minimal satu kasus review manual. Kasus harus berasal dari output generator yang sah, bukan dibuat tangan. |
| Customer 360 | Masih data contoh tanpa label | Data generator, berlabel batch, kolom Lifecycle/Churn band/Tier CLV | (1) Status identitas tampil PROVISIONAL padahal sudah APPROVED. Snapshot menyimpan status lama; baca status dari `identity.golden_customers`. (2) Consent belum tampil di profil (FRD langkah 2). |
| Feature Management | — | — | Tidak ada catatan. |
| Customer Segmentation | Lifecycle berbasis aturan | Tampil di Customer 360 | Definisi WIN_BACK belum diputuskan tim. |
| Churn Prediction | Model development, belum boleh dipakai | Disetujui (run #1) dan tampil | (1) Model belum terkalibrasi dan masih model pengembangan. (2) Review independen oleh manusia yang bukan pembuat model belum ada. (3) Window churn 90 atau 180 hari belum diputuskan tim. |
| Customer Lifetime Value | Formula ada, skor belum tampil | Tampil: historis + proyeksi 12 bulan, retensi empiris dari data generator | (1) Faktor retensi mendekati 1, sehingga 68 pelanggan PLATINUM. Tinjau kewajarannya. (2) Satu pelanggan DORMANT tidak punya CLV, karena faktornya tidak bisa dihitung. (3) Konflik: FRD punya BRONZE, validator beku tidak; FRD memakai band churn, definisi v1.5 memakai lifecycle. Perlu keputusan tim. (4) Audit `CLV_RUN_COMPLETED` belum ada. |
| Propensity Scoring | Model development | Tampil: retail dan perpanjangan membership | (1) Booking belum didukung sumber data. (2) Kalibrasi isotonic memperburuk retail. (3) PSI renewal menyarankan retrain. |
| Next-Best-Action | Mesin EV ada, hasil "Kosong" | Rekomendasi nyata di Preview (18 dari 86 pelanggan); Production menunggu env (bagian Moses) | (1) Parameter EV belum diputuskan tim. (2) Evaluasi lambat, sekitar 10 detik per pelanggan di Vercel. |
| Personalized Nudge | Template, bukan LLM | Draf dari template, pratinjau, simpan, audit, consent fail-closed | Alur FRD langkah 4 belum ada: tolak draf, edit, riwayat versi, dan persetujuan per versi. Template tanpa LLM diperbolehkan (ADR-11). |
| Campaign Management | Dengan persetujuan | Bisa dibuat dan disetujui | (1) **Pembuat kampanye bisa menyetujui kampanyenya sendiri** (temuan reviewer). Ini melanggar FRD §4, jadi tolak bila penyetuju sama dengan pembuat. (2) API menerima channel `email`, padahal worker hanya `*_sim`; validasi di skema request. (3) Belum ada audiens dari segmen + skor, beserta daftar pelanggan yang tersaring dan alasannya (FRD langkah 3). |
| Experimentation | Treatment vs control | Logika pembagian ada | Isi treatment/control masih 0, karena peluncuran kampanye butuh worker standalone (koordinasi dengan James, PR #107). |
| Conversion & Revenue Attribution | Uplift ada di kode, belum tampil | UI menampilkan `AWAITING_OUTCOMES` beserta data yang dibutuhkan | Data generator tidak punya exposure, conversion, maupun holdout, jadi angka tidak boleh dikarang. Yang bisa dikerjakan: jalur pencatatan outcome nyata setelah kampanye diluncurkan, plus endpoint baca hasil `compute_uplift` dan `attribute_conversions`. Selama data belum ada, modul tetap "Sebagian". |
| Revenue Forecasting | Belum tersambung ke API/UI | Tampil di Dashboard (moving average 3 bulan, rentang dari backtest) | (1) Belum ada forecast per segmen. (2) Belum ada skenario dampak kampanye (FR-FCT-002). (3) Hasil forecast belum disimpan, dan belum ada audit `FORECAST_GENERATED`. (4) Interval statistik (FRD Q-07) belum ada. |
| Model & Strategy Monitoring | Drift dan pemantauan | Ada | — |
| Privacy, Consent & Audit | Fail-closed pada consent | Ada | Consent perlu ditampilkan di profil (lihat Customer 360). |

**Urutan yang disarankan untuk Christ:**
1. Campaign Management (1) dan (2): kecil, tapi menyangkut aturan FRD.
2. Customer 360: status PROVISIONAL dan consent di profil.
3. Personalized Nudge: alur tolak, edit, dan versi.
4. Identity Resolution: endpoint dan UI persetujuan.
5. Customer Data Integration: status ingest dan kualitas data.
6. Campaign Management (3): audiens dari segmen + skor.
7. Revenue Forecasting dan Attribution: hanya bagian yang bisa dikerjakan dengan jujur.
8. Butir "keputusan tim" (window churn, WIN_BACK, parameter EV, konflik CLV): diputuskan bersama
   lalu dicatat, bukan diputuskan sepihak di kode.

## D. Bagian Moses: integrasi database dan web

Dicatat di sini supaya tidak dikerjakan dua kali. Christ tidak perlu mengerjakannya.

- Env mode demo NBA di Vercel Production, lalu redeploy dan verifikasi.
- Tab "Data Sistem" di Customer 360 sempat kosong di browser, padahal API membalas 200. Penyebab
  belum diketahui; dugaan cold start Neon atau timeout Vercel.
- Uji alur utuh di browser untuk setiap role.
- Migrasi dan grant di Neon setiap kali PR menambah migrasi atau kolom yang dibaca API.
- Refresh skor sebelum kedaluwarsa pada 4 Jan 2027 (cutoff 2026-12-05, berlaku 30 hari). Prosedurnya
  di `docs/moses_data_ai/GENERATOR_REFRESH_20261205.md`.
- Setelah penilaian: hapus env mode demo dari Production, nyalakan lagi Vercel Authentication untuk
  Preview, arsipkan database `neondb` lama, dan ganti password akun demo.

## E. Di luar tabel modul (perlu ditentukan penanggung jawabnya)

- UAT bisnis oleh penguji bukan pembuat kode (mentor): skenario langkah demi langkah dan lembar
  hasil kosong. Hasil hanya diisi penguji.
- Panduan demo singkat dalam satu dokumen.
- Laporan akhir 5–10 halaman, termasuk nama dan NIM anggota.
- Kualitas kode: `web/src/App.tsx` (±5.000 baris) perlu dipecah per halaman.
- PR lama yang masih terbuka: #107, #108, #99.
