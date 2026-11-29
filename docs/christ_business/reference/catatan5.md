# Catatan Pengerjaan 5 — Christ (Orang 2: Decisioning, Activation & Measurement)

Lanjutan `catatan4.md`. Dikerjakan 29 November 2026, menanggapi jawaban kedua mentor (Kak Gio) atas poin 2, 4, dan 5.

**Aturan kerja:** hanya `docs/christ_business/`. Putaran ini **tidak mengubah kode** (tidak ada perubahan di `services/`, `tests/`, `api/`, `worker/`, `web/`, `migrations/`, `contracts/`). Alasan untuk poin 4 ada di §3.

---

## 1. Poin 2: alasan churn (dikerjakan)

**Arahan Gio:** pertahankan jika sudah setidaknya 3 alasan; jika belum, tambahkan sampai 3.

Aturan sebelumnya ("tiga konsep teratas selalu tampil") saya ganti dengan pengisian bertahap yang mengikuti arahan itu persis (`reason_taxonomy.md` §7):

1. **Daftar dasar dipertahankan:** alasan model kuat (|kontribusi| ≥ 0,05, kedua arah) + faktor konteks yang berlaku. Bila ≥ 3, selesai, **tanpa tambahan**.
2. **Bila < 3, ditambah sampai 3**, berurutan: (a) konsep model yang lebih lemah, ditandai "Pengaruhnya kecil terhadap skor."; (b) rincian jendela waktu dari konsep yang sudah tampil (frekuensi 60/90/365 hari, pendapatan 90/365 hari), dipakai terakhir dan ditandai.
3. **Bila fitur observasi tidak cukup:** tampil apa adanya, `reasons_below_minimum`, skor tetap dipakai.

Setiap tambahan adalah kontribusi **nyata** model; tidak ada alasan yang dikarang. Perbaikan dari versi sebelumnya: kalimat "pengaruh kecil" kini hanya muncul bila memang diperlukan sebagai pengisi, bukan ditampilkan terus.

**Yang belum diketahui:** setelah aturan ini, berapa persen prediksi benar-benar punya 3 alasan. Data development Moses: 99,0% (50.141/50.640) punya 3 alasan di tingkat fitur; 82,6% (41.830/50.640) punya ≥ 3 konsep. Saya **tidak** mengukur hasil aturan baru. Moses perlu mengukurnya sebelum persentase apa pun diklaim.

## 2. Poin 5: RFM (dikerjakan)

**Arahan Gio:** ikuti apa yang diminta Moses. Moses meminta dua hal berbeda dalam dua waktu:

| Waktu | Permintaan Moses |
|---|---|
| Awal (P8, C6, 20 Nov) | Tetapkan populasi aktif kuintil, recency/frequency/monetary dari pembelian positive-net, field monetary otoritatif, dan pemetaan kuintil ke nama segmen |
| **Terbaru (update 26-27 Nov)** | **"P8 RFM di luar MVP"** |

Yang terbaru yang saya ikuti: **RFM di luar MVP**. Permintaan awalnya saya catat sebagai syarat bila RFM kelak dipakai (`target_definitions.md` §3.3), tanpa mengisi nilainya, karena Moses sendiri tidak akan membangun kuintil sebelum definisinya ada dan melarang mengarang nama segmen. Konsisten dengan dokumen sebelumnya; tidak ada perubahan keputusan.

## 3. Poin 4: aksi lintas segmen (diperiksa; tidak ada kode yang diperbaiki, ada keputusan untukmu)

**Arahan Gio:** jika menyimpang, peringatkan pembuatnya; jika pembuatnya Christ, perbaiki.

### 3.1 Koreksi atas pernyataan saya sendiri
Di pesan untuk Gio saya menulis bahwa aksi lintas segmen "sedikit menyimpang dari pembatasan per segmen di Requirement Bab 4". **Itu tidak akurat.** Setelah membaca Requirement:
- Tabel Bab 4 **tidak membatasi segmen** untuk `COMPLAINT_RESOLUTION`, `RELATIONSHIP_MANAGER_CONTACT`, dan `RENEWAL_REMINDER`.
- Bab 1 (lifecycle) **tidak mewajibkan** `NO_ACTION` untuk CHURNED atau REACTIVATED, dan `NEVER_TRANSACTED` bahkan **tidak ada** di Requirement (segmen buatan proyek).
- Aturan `NO_ACTION` untuk tiga segmen itu adalah **tulisan Christ sendiri** (`target_definitions.md` §3.1, v1.4).

Jadi perilaku lintas segmen di kode **sesuai Requirement**. Yang "bertentangan" hanya dengan matriks internal Christ, dan itu sudah didamaikan di §3.2.A ("Opsi A"). **Tidak ada yang perlu diperbaiki dan tidak ada yang perlu diperingatkan** untuk poin 4 itu sendiri. Perlu dikoreksi ke Gio (draf di §6).

### 3.2 Penyimpangan lain dari Bab 4 yang saya temukan
Saat memeriksa, saya menemukan penyimpangan nyata dari Bab 4 yang **ditulis Christ** (tercatat di `target_definitions.md` §3.2). Dampaknya saya ukur dengan menjalankan engine:

| # | Bab 4 | Kode sekarang (diukur) | Jika disesuaikan dengan Bab 4 | Penulis |
|---|---|---|---|---|
| 1 | `RETENTION_OUTREACH`: Churn Risk **HIGH** | HIGH **dan** VERY_HIGH. AT_RISK + GOLD + VERY_HIGH → `RETENTION_OUTREACH` | Pelanggan GOLD berisiko VERY_HIGH → **`NO_ACTION`** (PLATINUM VERY_HIGH tetap ke RM) | Christ (§3.2.D) |
| 2 | `EDUCATION`: pelanggan **Baru (New)** | NEW **dan** OCCASIONAL. OCCASIONAL + LOW → `EDUCATION` | OCCASIONAL → `NO_ACTION` | Christ (§3.2.B; kode diubah di v1.4) |
| 3 | `RENEWAL_REMINDER`: **Propensity Renew tinggi** | Tanpa ambang. `propensity_renew` 0,1 + sisa 10 hari → `RENEWAL_REMINDER` | Wajib `propensity_renew ≥ 0,6` (angka yang sama dengan UPSELL, placeholder). **Belum ada produser `propensity_renew`**, jadi di data nyata pengingat tidak akan menyala sampai Moses menghasilkannya | Christ (§3.2.C) |
| 4 | `RM_CONTACT`: CLV ≥ 1 juta dengan Churn HIGH/VERY_HIGH **atau keluhan aktif** | Hanya jalur risiko. PLATINUM + MEDIUM + keluhan berat → `COMPLAINT_RESOLUTION` (prioritas #1) | Menambah pemicu keluhan di RM. **Praktis tanpa dampak** karena `COMPLAINT_RESOLUTION` tetap menang | Christ (§3.2.A) |
| 5 | `WIN_BACK_OFFER`: Dormant "**91-180** hari" | Jendela DORMANT Bab 1 (181-365 hari) | **Tidak bisa diperbaiki dengan kode**: Bab 4 bertentangan dengan Bab 1 (91-180 = AT_RISK di Bab 1) | **Requirement sendiri**, bukan Christ. Perlu keputusan Gio |
| 6 | `CROSS_SELL`: "belum memiliki produk di kategori" | Tidak ditegakkan | Butuh data. Rantai data ada (transaksi → `transaction_items.item_code` → `catalogue_items.category`), tetapi **belum ada yang mengisi `purchased_categories`** ke engine | **Moses/James** (feed); Christ menegakkan setelah ada |

Yang sudah sesuai: syarat UPSELL tenure ≥ 60 hari (`evaluator.py`).

### 3.3 Mengapa saya tidak langsung mengubahnya
Arahan Gio ("jika Christ yang membuat, perbaiki") jelas untuk **penyimpangan**; poin 4 yang ia tanyakan ternyata bukan penyimpangan. Butir 1-4 di atas adalah temuan baru di luar pertanyaan Gio, dan dampaknya nyata (GOLD VERY_HIGH tanpa aksi, OCCASIONAL tanpa aksi, pengingat renewal praktis mati). Mengubah perilaku keputusan NBA lima hari sebelum pengumpulan tanpa konfirmasimu berisiko, jadi saya berhenti di sini.

### 3.4 Pilihan untukmu (kerjakan setelah memutuskan)
- **A. Ikuti arahan Gio secara harfiah:** sesuaikan butir 1-4 dengan Bab 4. Saya ubah `evaluator.py` dan `catalogue.py`, perbarui matriks di `target_definitions.md` §3.1 (test `test_lifecycle_matrix.py` membaca tabel itu), dan perbarui test serta demo. Konsekuensinya seperti di tabel.
- **B. Pertahankan sebagai penyimpangan sengaja** dan minta Gio menyetujuinya, karena konsekuensi bisnisnya (butir 1 dan 2) baru ia ketahui sekarang. Kalimat siap kirim di §6.
- **C. Campuran:** sesuaikan butir 4 (tanpa dampak) dan butir 3 (sesuai teks "Propensity tinggi"), pertahankan butir 1 dan 2 sampai Gio memutuskan.

Butir 5 dan 6 bukan pilihan: butir 5 menunggu keputusan Gio atas kontradiksi Requirement, butir 6 menunggu feed Moses/James.

## 4. Yang dikerjakan, per folder dan file

### `docs/christ_business/approved/`
- **`reason_taxonomy.md` (diedit).** §7 ditulis ulang menjadi pengisian bertahap; §8 ditambah tabel teks rincian jendela waktu; §5 dan §10 disesuaikan; header revisi 29 Nov.
- **`target_definitions.md` (diedit).** §1.3 butir "minimal tiga alasan" mengikuti arahan Gio; §3.3 RFM ditulis ulang mengikuti Moses (di luar MVP + syarat bila kelak dipakai).
- **`GATE_A_REVIEW_REQUEST_2026-11-19.md` (diedit).** Tabel jawaban mentor diperbarui untuk butir (b), (d), (e).

### `docs/christ_business/integration/`
- **`JAWABAN_P1_P8_ISSUE70_CHRIST.md` (diedit).** P7 ditulis ulang, P8 mengikuti Moses, tabel status disesuaikan.
- **`UI_SCORE_STATES_SPEC.md` (diedit).** §9: aturan tampil alasan (dasar dipertahankan; tambahan ditandai, penanda tidak disembunyikan).

### `docs/christ_business/reference/`
- **`catatan5.md`**: file ini.

## 5. Catatan untuk rekan (tanpa menyentuh file mereka)

**Moses**
- Terapkan pengisian bertahap `reason_taxonomy.md` §7 di formatter (dasar kuat → konsep lemah bertanda → rincian jendela bertanda → apa adanya + `reasons_below_minimum`). **Ukur ulang** persentase prediksi development yang mencapai 3 alasan.
- RFM: tidak ada pekerjaan; sesuai keputusanmu, di luar MVP.
- Butir 6 §3.2: bila ingin `CROSS_SELL` menegakkan "belum memiliki produk di kategori", perlu feed `purchased_categories` (rantai data ada). Bukan permintaan untuk minggu ini.
- Butir 3 §3.2: `propensity_renew` belum punya produser; jika opsi A/C dipilih, pengingat renewal menunggu itu.

**James dan Marvin**
- Tidak ada permintaan baru. (Marvin: UI menampilkan kalimat penanda alasan tambahan, tidak menyembunyikannya, sesuai spec §9.)

## 6. Yang perlu Christ lakukan

1. **Putuskan A, B, atau C** untuk butir 1-4 §3.2. Beri tahu saya, dan saya kerjakan (kode + test + dokumen) dalam satu putaran.
2. **Koreksi ke Gio:** perilaku lintas segmen tidak menyimpang dari Bab 4; sebutkan juga penyimpangan lain yang kamu pilih untuk dipertahankan (opsi B/C). Draf ada di balasan pengerjaan ini.
3. Beri tahu Moses tentang pengisian bertahap alasan dan permintaan ukur ulang.
4. **Jangan mengisi approver/tanggal** dokumen sebelum semua butir dijawab tertulis oleh Gio.

## 7. Verifikasi

| Pemeriksaan | Hasil |
|---|---|
| Perubahan kode putaran ini | **Tidak ada** (hanya dokumen); hasil test putaran sebelumnya tidak berubah (1785 passed seluruh repo) |
| Dampak penyimpangan §3.2 | Diukur dengan menjalankan `NBAEngine` pada skenario masing-masing (hasil di tabel) |
| Isi Requirement Bab 1 dan Bab 4 | Dibaca langsung dari `Requirement_Capstone.md` |
| Permintaan RFM Moses | Dibaca dari `CHRIST_V14_RECONCILIATION_MESSAGE_2026-11-20.md` (P8) dan `CROSS_TEAM_ACTION_REQUESTS_2026-11-20.md` (C6) |

## 8. Yang sengaja tidak dilakukan
- Tidak mengubah perilaku keputusan NBA tanpa konfirmasimu (butir 1-4 §3.2).
- Tidak mengisi approver/tanggal, dan tidak menyebut Gate A disetujui.
- Tidak mengklaim persentase prediksi yang punya tiga alasan setelah aturan baru.
- Tidak mengarang definisi RFM atau nama segmen RFM.
