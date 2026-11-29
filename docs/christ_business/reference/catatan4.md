# Catatan Pengerjaan 4 — Christ (Orang 2: Decisioning, Activation & Measurement)

Lanjutan `catatan3.md`. Dikerjakan 29 November 2026, menanggapi jawaban tertulis mentor (Kak Gio) atas lima butir Gate A.

**Aturan kerja:** hanya `docs/christ_business/`. Putaran ini **tidak mengubah kode apa pun** (tidak ada perubahan di `services/`, `tests/`, `api/`, `worker/`, `web/`, `migrations/`, `contracts/`). Perubahan murni dokumen.

---

## 1. Jawaban mentor dan statusnya

| Butir | Jawaban Kak Gio | Status |
|---|---|---|
| 1. Horizon churn 90 hari | **Setuju** | Selesai |
| 2. Alasan churn | Minta **ditambah sampai minimal 3** | Dijawab di §2; **menunggu tanggapan mentor** |
| 3. Pembulatan CLV (tier dari nilai tepat, half-up hanya simpan/tampil) | **Setuju** | Selesai |
| 4. Aksi lintas segmen | Bertanya artinya | Dijelaskan di §3; menunggu jawaban |
| 5. RFM di luar MVP | Bertanya artinya | Dijelaskan di §3; menunggu jawaban |

**Yang boleh dan tidak boleh dicatat sebagai persetujuan:** ini persetujuan **sebagian**, tertulis dan beratribusi, tetapi diteruskan Christ lewat tempel pesan. Karena itu dicatat per butir dengan tanggal dan saluran, dan **kolom approver/tanggal untuk dokumen secara keseluruhan tetap PENDING** (butir 2, 4, 5 belum disetujui). Simpan tangkapan layar pesan Kak Gio sebagai bukti.

## 2. Butir 2: "tambahkan alasan sampai minimal 3"

**Pertanyaan yang saya jawab dulu dengan data, bukan asumsi:** berapa banyak prediksi yang sudah punya tiga alasan? Dari dokumen Moses (data development, 50.640 prediksi):
- **50.141 (99,0%)** punya tiga alasan di tingkat fitur, tetapi mayoritas tiga teratasnya adalah tiga jendela waktu (60/90/365 hari) dari **satu** konsep frekuensi, sehingga bukan tiga alasan bisnis berbeda (kesimpulan Moses sendiri di `REASON_CODE_LIMITATION_DEV_2026-11-19.md`).
- **41.830 (82,6%)** punya tiga **konsep** berbeda menurut pengelompokan development Moses dan ambang 0,05. Sisanya 8.810 (17,4%) kurang dari tiga. Ini bukan klaim kepatuhan FRD.

**Temuan yang mengoreksi aturan saya sendiri.** Aturan 26-28 Nov hanya menghitung alasan yang **menaikkan** risiko. Producer Moses justru memeringkat kontribusi "regardless of direction" (`churn_reasons.py`), dan FRD meminta kode alasan untuk setiap prediksi. Jadi aturan saya lebih ketat dari keduanya dan menyebabkan lebih banyak kasus di bawah tiga. Itu dicabut.

**Jawaban yang tidak menambah alasan palsu** (`reason_taxonomy.md` §5-§8):
1. **Kedua arah dihitung** sebagai alasan (menaikkan dan menurunkan risiko).
2. **Tiga konsep model teratas selalu tampil** bila ≥ 3 konsep punya fitur observasi. Konsep ber-|kontribusi| < 0,05 diberi penanda **"Pengaruhnya kecil terhadap skor."** Ambang 0,05 berubah fungsi: dari "menyembunyikan" menjadi "menandai". Setiap alasan tetap kontribusi nyata model.
3. **Faktor konteks** (`MEMBERSHIP_EXPIRING`, `UNRESOLVED_COMPLAINT`, dari putaran 28 Nov) ditambahkan bila berlaku.
4. **Tiga jendela frekuensi tetap satu alasan** (alasan di atas).
5. Bila < 3 konsep observasi: tampil apa adanya, `reasons_below_minimum`, skor tetap dipakai.

**Yang tidak saya lakukan:** mengaktifkan `NO_CROSS_CATEGORY`. Rantai data kategori ada (transaksi → `transaction_items.item_code` → `catalogue_items.category`), tetapi tidak ada loader atau feed yang mengisi `purchased_categories` ke engine, dan "lintas kategori" belum punya definisi. Mengaktifkannya sekarang berarti mengarang definisi dan sumber data. Jadi tetap nonaktif, dengan syarat aktivasi tertulis.

**Pilihan yang saya serahkan ke mentor:** menghitung tiga jendela frekuensi sebagai tiga alasan memenuhi angka tiga pada 99,0% prediksi, tetapi itu bukan tiga alasan bisnis berbeda. Tidak direkomendasikan; mentor yang memutuskan.

**Yang belum diketahui:** setelah aturan ini, berapa persen prediksi benar-benar punya tiga alasan. Syaratnya ≥ 3 konsep dengan fitur observasi; saya **tidak** mengukurnya. Moses perlu mengukur ulang pada data development sebelum angka apa pun diklaim.

## 3. Butir 4 dan 5 (penjelasan untuk mentor)

**Butir 4, aksi lintas segmen.** Sistem membagi pelanggan ke segmen siklus hidup. Tiga segmen: `CHURNED` (tidak ada aktivitas lebih dari 365 hari dan membership sudah lama habis atau tidak ada), `REACTIVATED` (baru kembali bertransaksi dalam 30 hari terakhir), dan `NEVER_TRANSACTED` (belum pernah ada aktivitas). Untuk ketiganya sistem **tidak mengirim promosi** (`NO_ACTION`). Yang diputuskan: **tiga aksi non-promosi tetap boleh** walau segmennya demikian, yaitu (1) kontak Relationship Manager untuk pelanggan PLATINUM berisiko tinggi, (2) pengingat perpanjangan bila sisa membership ≤ 15 hari, (3) penyelesaian keluhan. Contoh: pelanggan `REACTIVATED` yang membership-nya habis dalam 10 hari tetap menerima pengingat perpanjangan. Satu hal jujur untuk disebut: ini sedikit menyimpang dari pembatasan per segmen di Requirement Bab 4 (tercatat di `target_definitions.md` §3.2). Dikunci di `tests/decision/test_cross_segment_matrix.py`.

**Butir 5, RFM.** RFM (Recency, Frequency, Monetary) adalah metode segmentasi klasik yang menilai pelanggan 1-5 pada tiga dimensi itu. Requirement hanya menyebutnya sebagai penjelasan, tanpa definisi jendela waktu, field uang, atau pemetaan nama segmen, dan engine tidak memakainya. Keputusan NBA memakai skor churn, tier CLV, dan lifecycle. Usulan: **RFM tidak dibuat di MVP**; bila kelak dibutuhkan, definisinya ditulis lengkap sebagai versi baru dokumen.

## 4. Yang dikerjakan, per folder dan file

### `docs/christ_business/approved/`
- **`reason_taxonomy.md` (diedit).** Header revisi 29 Nov; §5 ambang 0,05 menjadi penanda; §6 kedua arah dihitung; §7 ditulis ulang (permintaan mentor, data Moses, aturan akhir, pilihan untuk mentor); §8 kalimat penanda "pengaruh kecil"; §10 status terbuka (Moses mengukur ulang).
- **`target_definitions.md` (diedit).** §1.3 butir "minimal tiga alasan" ditulis ulang; riwayat revisi ditambah "Revisi 29 Nov"; §8 memuat **status jawaban mentor per butir** (dengan penegasan bahwa ini persetujuan sebagian dan approver dokumen tetap PENDING).
- **`GATE_A_REVIEW_REQUEST_2026-11-19.md` (diedit).** Tabel jawaban mentor per butir ditambahkan di bagian atas.

### `docs/christ_business/integration/`
- **`JAWABAN_P1_P8_ISSUE70_CHRIST.md` (diedit).** Baris status P7 dan seluruh bagian P7 ditulis ulang.
- **`UI_SCORE_STATES_SPEC.md` (diedit).** §9: aturan tampil alasan model kedua arah dan penanda "pengaruh kecil" (tidak boleh disembunyikan).

### `docs/christ_business/reference/`
- **`catatan4.md`**: file ini.

## 5. Catatan untuk rekan (tanpa menyentuh file mereka)

**Moses**
- Terapkan aturan `reason_taxonomy.md` §5 dan §7 di formatter: kedua arah dihitung, top-3 konsep dengan penanda "pengaruh kecil", `reasons_below_minimum` bila < 3 konsep observasi.
- **Ukur ulang** berapa persen dari 50.640 prediksi development yang punya ≥ 3 konsep dengan aturan ini. Angka 82,6% adalah ukuran dengan ambang 0,05 sebagai batas muncul, bukan aturan baru.
- Tidak perlu mengubah kode pembulatan CLV (disetujui mentor, selaras kode).

**Marvin**
- Tampilkan alasan kedua arah dan kalimat penanda "Pengaruhnya kecil terhadap skor." Jangan menyembunyikannya (spec §9).

**James**
- Tidak ada permintaan baru. Feed kelayakan dan komplain tetap dibutuhkan agar faktor konteks terisi. Feed `purchased_categories` hanya relevan bila kelak `NO_CROSS_CATEGORY` diaktifkan.

## 6. Yang perlu Christ lakukan

1. **Balas Kak Gio** dengan jawaban untuk butir 2, 4, 5 (draf ada di balasan pengerjaan ini). Minta konfirmasi tertulis lagi, sebelum **Selasa 1 Desember**.
2. **Simpan tangkapan layar** pesan Kak Gio sebagai bukti persetujuan butir 1 dan 3.
3. **Jangan mengisi approver/tanggal** dokumen secara keseluruhan sampai butir 2, 4, 5 dijawab tertulis.
4. Beri tahu Moses tentang aturan alasan yang baru dan permintaan ukur ulang.
5. **Push:** file kumulatif sama seperti putaran sebelumnya ditambah revisi dokumen ini; jangan ikutkan file di luar area Christ; gunakan `black>=24,<26`.

## 7. Verifikasi

| Pemeriksaan | Hasil |
|---|---|
| `pytest tests/decision` + `tests/security/test_allowlist.py` | 970 passed |
| `ruff check .`, `black --check .` (black 25.12, rentang CI) | bersih |
| Kode diubah putaran ini | **Tidak ada** (hanya dokumen); hasil 1785 test seluruh repo dari putaran sebelumnya tidak berubah |
| Angka 99,0% dan 82,6% | dihitung ulang dari 50.141, 41.830, dan 50.640 yang tertulis di dokumen Moses |
| Diff terhadap zip 8 (basis) | 9 file diubah, 9 file baru (kumulatif, termasuk file ini), semua di area Christ |

## 8. Yang sengaja tidak dilakukan
- Tidak mengisi approver/tanggal dokumen, dan tidak menyebut Gate A "disetujui".
- Tidak menambah alasan dari fitur atau data yang tidak ada; tidak mengaktifkan `NO_CROSS_CATEGORY`.
- Tidak menghitung tiga jendela frekuensi sebagai tiga alasan.
- Tidak mengubah kode, dan tidak mengklaim persentase prediksi yang punya tiga alasan setelah aturan baru (belum diukur).
