# Serah terima ke Christ — kekurangan proyek per 9 Des 2026

Disusun atas permintaan Moses (pemilik proyek) dari audit reviewer dan pengecekan terakhir.
Dokumen ini **tidak berisi password, URL database, atau rahasia lain**.

> Catatan: sebagian temuan reviewer (prediction run 0, forecast 404, hanya 1 akun) tidak cocok
> dengan keadaan setelah 9 Des 2026. Kemungkinan reviewer menguji keadaan lama atau
> deployment lain. **Verifikasi ulang setiap temuan sebelum mengerjakannya.**

## A. Kondisi saat ini (titik awal)

**Kode**
- `main` ada di `d4f4c48`. PR yang sudah di-merge:
  - #119: Customer 360 dari data generator.
  - #121: revenue forecast.
  - #122: skor di Customer 360, draf nudge, alasan NBA dan attribution.
  - #123: batch generator 5 Des, grant per kolom tanpa PII, migrasi 0029.
  - #125: saklar mode demo di Production.
- Setiap merge ke `main` otomatis men-deploy staging. Merge hanya setelah semua CI hijau dan pemilik proyek menyetujui.

**Web**
- Web yang dikumpulkan ke mentor: `https://vteki-customer-intelligence-three.vercel.app` (Vercel Production).
- Preview: `vteki-customer-intelligence-git-66a6b0-moses-satriyos-projects.vercel.app`.
- `DATABASE_URL` untuk Production dan Preview sudah menunjuk ke database `vteki_demo1205`.

**Database (Neon project `vteki-demo100-staging`)**
- **Aktif: `vteki_demo1205`.**
  - Batch generator `159972783102139e…09345`, tanggal akhir 2026-12-05.
  - 100 pelanggan, 862 transaksi; migrasi di `0029_expand_trace_customer_code`.
  - Run model #1: *reviewed* dan *usage approved*, 100 record. Skornya bisa dipakai lewat CR-DEMO-01, karena kontrak skornya masih SCHEMA_PARTIAL.
  - 100 identitas Golden disetujui lewat koneksi owner database, dengan audit `identity.golden_approved_owner_instruction`.
- **Lama: `neondb`.** Batch `96c661af…`, sudah tidak dipakai web. Migrasinya juga sudah di 0029.
- **Akun:** 4 akun role (admin, analyst, operator, campaign manager). Passwordnya dikirim Moses lewat jalur privat.

**Script**
- Script pemuat dan verifikasi Neon ada di laptop Moses, **bukan di repo**. Kalau dibutuhkan, minta Moses mengirimnya atau memindahkannya ke repo tanpa rahasia.
- Prosedur regenerasi dan scoring: `docs/moses_data_ai/GENERATOR_REFRESH_20261205.md`.

**Akses yang dibutuhkan Christ:** GitHub, Vercel project, dan Neon (role owner untuk migrasi dan grant).

## B. Aturan proyek yang wajib dipegang

1. **Data:** hanya data dari generator Moses.
   - Tidak boleh ada data karangan, fixture, placeholder, atau skor hardcode.
   - `scripts/seed_demo_approved_model.py` dan `scripts/demo_synthetic_score_flow.py` tidak boleh dipakai.
   - Ground truth generator (trajektori, `injected_campaign_effects`) tidak boleh dipakai sebagai fitur, label, atau hasil, karena itu bocoran jawaban.
2. **File beku:** jangan mengedit `services/decision/nba/serving.py`, `score_contract.py`, `lifecycle()`, `AIScores`, atau `contracts/INTG-v1.0`.
3. **Kejujuran:**
   - "UAT 14/14" yang lama hanya dry run lokal, bukan UAT.
   - Review dan izin pakai run #1 dilakukan oleh agen atas instruksi Moses, **bukan review independen**. Di sistem, `model_author` tercatat sebagai akun analyst karena aturan pemisahan tugas; model sebenarnya dilatih oleh Moses.
4. **Production milik James:** jangan disentuh.
5. **Rahasia:** jangan pernah mencetak atau meng-commit password, URL database, email asli, atau token.

## C. Kekurangan, diurutkan dari prioritas tertinggi

### P0 — sebelum demo atau penilaian

1. **Mode demo NBA di Production belum diverifikasi.**
   - Pastikan env `VTEKI_ALLOW_SYNTHETIC_DEMO=true` dan `VTEKI_ALLOW_SYNTHETIC_DEMO_IN_PRODUCTION=true` terpasang di scope Production.
   - Redeploy Production dari commit yang memuat PR #125.
   - Selesai bila evaluasi NBA di three.vercel.app memberi rekomendasi. Sebagai pembanding, di Preview 18 dari 86 pelanggan mendapat aksi.
2. **Tab "Data Sistem" di Customer 360 kosong di browser.**
   - Gejala: banner "Sebagian data belum dapat dimuat" untuk daftar pelanggan, Golden, kampanye, dan antrean identitas.
   - Dicoba langsung ke API, semua endpoint membalas 200, baik satu per satu maupun paralel. Penyebabnya belum diketahui.
   - Dugaan (belum terbukti): database Neon sedang tidur (cold start), atau timeout fungsi Vercel.
   - Langkah: periksa status dan waktu tiap request lewat DevTools → Network. Kalau terbukti cold start, tambahkan retry saat halaman dimuat.
3. **Uji alur utuh di browser belum pernah dilakukan.**
   - Alur: Customer 360 → Tinjau Hasil Model → Rekomendasi → Kampanye → Draf nudge → Pemantauan, untuk setiap role.
   - Sejauh ini verifikasi hanya lewat API dan tes dengan respons tiruan.
4. **Pembuat kampanye bisa menyetujui kampanyenya sendiri** (temuan reviewer, belum dicek).
   - Gejala: `created_by = approved_by` diterima. Ini melanggar FRD §4.
   - Perbaikan: endpoint approve di `api/campaigns.py` menolak (403/409) kalau penyetuju sama dengan pembuat. Tambahkan tesnya.
5. **Validasi channel kampanye** (temuan reviewer, belum dicek).
   - Gejala: API menerima `email`, padahal worker hanya menerima `*_sim`.
   - Perbaikan: batasi nilai channel di skema request API.
6. **UAT bisnis oleh penguji bukan pembuat kode.**
   - Penguji: mentor, dengan akun operator atau campaign manager.
   - Buat skenario langkah demi langkah dalam bahasa Indonesia, plus lembar hasil kosong (lolos/gagal, catatan, tanggal, nama penguji).
   - Hasilnya hanya boleh diisi oleh penguji.
7. **Akun demo per peran:** sudah ada. Tinggal didokumentasikan di laporan, tanpa password.
8. **Panduan demo singkat.** Satu dokumen, pengganti "115 dokumen tersebar": URL, akun per role, urutan klik, apa yang ditunjukkan, dan batasannya.
9. **Laporan akhir 5–10 halaman.**
   - Isi: modul yang lengkap dan yang sebagian, beserta alasannya.
   - Wajib jujur soal: review model oleh agen, attribution yang menunggu data outcome, data generator, dan batasan model.
   - Nama dan NIM anggota belum ada.

### P1 — kekurangan fungsional yang terlihat penguji

10. **Status identitas tampil PROVISIONAL.**
    - Di database sudah APPROVED, tapi `customer360.profile_snapshots` dan `rfm_lifecycle_snapshots` menyimpan status saat snapshot dibuat.
    - Perbaikan: status dibaca dari `identity.golden_customers`, atau snapshot dibuat ulang setelah persetujuan.
11. **Tidak ada jalur API/UI untuk menyetujui identitas Golden.**
    - Antrean review identitas kosong, karena generator demo100 tidak menghasilkan kasus ambigu.
    - FRD langkah 1 meminta minimal satu kasus review manual.
    - Yang dibutuhkan: endpoint dan UI review identitas, plus sumber kasus review dari output generator yang sah.
12. **Consent tidak tampil di profil Customer 360** (FRD langkah 2). Consent sebenarnya dipakai NBA dan nudge di belakang layar.
13. **Audiens kampanye.**
    - Belum ada audiens dari segmen + skor, beserta daftar pelanggan yang tersaring dan alasannya (FRD langkah 3).
    - Sekarang kampanye hanya terhubung ke satu keputusan NBA.
14. **Draf pesan: tolak, edit, setujui, dengan riwayat versi** (FRD langkah 4).
    - Sudah ada: draf dari template (tanpa LLM, sesuai ADR-11), pratinjau, simpan, audit `campaign.nudge_drafted`, dan consent fail-closed.
    - Belum ada: tombol tolak, edit, riwayat versi, dan persetujuan per versi.
15. **Exposure treatment/control dan peluncuran kampanye.** Keduanya butuh worker standalone (bagian James, PR #107 roles SQL). Di staging isinya masih 0.
16. **Ingest dan kualitas data** (FRD langkah 1). Belum ada UI maupun endpoint (reviewer mendapat 404). Data hanya dimuat lewat script.

### P2 — batasan yang dijelaskan, bukan dipaksakan

17. **Conversion & Revenue Attribution tetap "Sebagian".**
    - Data generator tidak punya data exposure, conversion, maupun holdout, jadi statusnya `AWAITING_OUTCOMES`.
    - UI sudah menjelaskan data apa yang dibutuhkan.
18. **Revenue forecast belum memenuhi semua poin FRD.**
    - Belum ada forecast per segmen.
    - Belum ada skenario dampak kampanye (FR-FCT-002).
    - Hasil forecast belum disimpan, dan belum ada audit `FORECAST_GENERATED`.
    - Rentang dihitung dari error backtest, bukan interval statistik. Pertanyaan FRD Q-07 masih terbuka.
    - Definisi tiap angka belum bisa diklik.
19. **Model.**
    - Churn: masih model pengembangan dan belum terkalibrasi.
    - Propensity: booking belum didukung sumber data.
    - CLV:
      - Faktor retensi empiris mendekati 1, sehingga 68 pelanggan masuk PLATINUM.
      - Satu pelanggan DORMANT tidak punya CLV.
      - FRD punya tier BRONZE, tapi validator yang dibekukan tidak menerimanya. Karena itu ada dua field: `clv_tier` untuk validator dan `clv_tier_frd` untuk tampilan.
      - FRD mendasarkan retensi pada band churn, sedangkan definisi v1.5 pada segmen lifecycle. Konflik ini perlu diputuskan tim.
20. **Definisi bisnis yang belum diputuskan tim:** window churn 90 atau 180 hari, definisi WIN_BACK, dan parameter EV.
21. **Skor kedaluwarsa pada 4 Jan 2027.**
    - Cutoff skor 2026-12-05, masa berlaku 30 hari. Setelah itu NBA menolak dengan `SCORE_EXPIRED`.
    - Agar tetap jalan, jalankan ulang generator dan scoring dengan tanggal akhir baru, sesuai prosedur di dokumen refresh.
22. **Evaluasi NBA lambat:** sekitar 10 detik per pelanggan di Vercel.
23. **Kualitas kode.**
    - Seluruh UI di `web/src/App.tsx` (±5.000 baris), perlu dipecah per halaman.
    - Ada tes yang kadang gagal: timeout scheduler dan run pertama `customer_csv_export`.
24. **Label.**
    - `api/synthetic_feed.py` masih memakai "Data Contoh / Simulasi Demo" setiap kali data ditandai `is_simulated`.
    - Asal badge "SINTETIS — hasil generator" yang disebut reviewer belum diketahui.

### P3 — beres-beres setelah penilaian

25. Hapus kedua env mode demo dari Vercel Production, lalu nyalakan lagi Vercel Authentication untuk Preview.
26. `vteki-changed-files-only.zip` masih ada di riwayat Git dari PR #118 (sudah di-revert). Isinya tidak memuat rahasia.
27. Arsipkan atau hapus database `neondb` lama, lalu ganti password akun demo.
28. PR lama yang masih terbuka: #107, #108, #99.

## D. Urutan kerja yang disarankan

1. Butir 1–3: pastikan web yang dikumpulkan benar-benar jalan dari ujung ke ujung.
2. Butir 4–5: perbaikan kecil yang menyangkut aturan FRD.
3. Butir 6, 8, 9: UAT, panduan demo, laporan.
4. Kalau masih ada waktu: butir 10, 12, 14 dulu karena paling kecil, lalu 11, 13, 15, 16.
5. Butir P2 cukup dijelaskan di laporan.
