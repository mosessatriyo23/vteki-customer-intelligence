# Catatan Pengerjaan 6 — Christ (Orang 2: Decisioning, Activation & Measurement)

Lanjutan `catatan5.md`. Dikerjakan 29 November 2026, menindaklanjuti jawaban mentor (Kak Gio): **"Sesuaikan saja dengan Bab 4, Christ."**

**Berbeda dari putaran 2-5, putaran ini mengubah kode** (area Christ: `services/decision/`, `tests/decision/`, dan `docs/christ_business/`). Tidak ada perubahan di `api/`, `worker/`, `web/`, `migrations/`, `services/data/`, `contracts/`.

---

## 1. Jawaban mentor dan pelaksanaannya

Pilihan yang saya tawarkan di `catatan5.md` §3.4 adalah A (sesuaikan semua dengan Bab 4), B (pertahankan sebagai penyimpangan), C (campuran). Jawaban Gio dibaca sebagai **A**. Ini juga jawaban untuk baris D3 di `GATE_A_REVIEW_REQUEST` ("Penyimpangan dari Bab 4 … Ubah `evaluator.py` + tes").

| # | Aturan | Sebelum | Sesudah (Bab 4) |
|---|---|---|---|
| 1 | `RETENTION_OUTREACH` | Churn Risk HIGH **dan** VERY_HIGH | **HIGH saja** |
| 2 | `EDUCATION` | NEW **dan** OCCASIONAL | **NEW saja** |
| 3 | `RENEWAL_REMINDER` | Sisa ≤ 15 hari, tanpa ambang propensity | Sisa ≤ 15 hari **dan** `propensity_renew ≥ 0,6` |
| 4 | `RELATIONSHIP_MANAGER_CONTACT` | PLATINUM + HIGH/VERY_HIGH | PLATINUM + (HIGH/VERY_HIGH **atau keluhan aktif**) |

**Yang BELUM diubah dan tetap menunggu Gio:** `WIN_BACK_OFFER`. Bab 4 menulis "91-180 hari", sedangkan Bab 1 menetapkan DORMANT = 181-365 hari (91-180 = AT_RISK). Itu kontradiksi di Requirement, bukan penyimpangan sepihak Christ. Jawaban "sesuaikan dengan Bab 4" tidak menyebut butir ini, dan mengikutinya harfiah berarti WIN_BACK ditawarkan ke pelanggan AT_RISK yang juga menerima retention. Jadi saya tidak mengasumsikannya. Pertanyaan siap kirim ada di §7.

## 2. Dampak nyata (diukur dengan engine, bukan perkiraan)

| Kondisi pelanggan | Sebelum | Sesudah |
|---|---|---|
| AT_RISK, GOLD, VERY_HIGH | `RETENTION_OUTREACH` | **`NO_ACTION`** |
| AT_RISK, PLATINUM, VERY_HIGH | `RELATIONSHIP_MANAGER_CONTACT` | tetap `RELATIONSHIP_MANAGER_CONTACT` |
| AT_RISK, GOLD, HIGH | `RETENTION_OUTREACH` | tetap `RETENTION_OUTREACH` |
| OCCASIONAL, LOW | `EDUCATION` | **`NO_ACTION`** |
| `propensity_renew` 0,1, sisa membership 10 hari | `RENEWAL_REMINDER` | **`NO_ACTION`** |
| PLATINUM, MEDIUM, keluhan `OPEN_MILD` / `IN_PROGRESS` | tidak eligible RM | **`RELATIONSHIP_MANAGER_CONTACT`** |
| PLATINUM + keluhan `OPEN_SEVERE` | `COMPLAINT_RESOLUTION` | tetap `COMPLAINT_RESOLUTION` (prioritas #1) |

Konsekuensi yang perlu disadari (sudah dijelaskan ke Gio sebelum ia menjawab): **pelanggan GOLD berisiko VERY_HIGH dan pelanggan OCCASIONAL tidak lagi mendapat aksi segmen**, dan **pengingat renewal praktis tidak menyala** sampai `propensity_renew` punya produser yang disetujui (hari ini hanya diteruskan loader `api/decision_inputs.py`, tidak ada yang menghasilkannya; kontrak skor tanpa itu sudah menghasilkan `NO_ACTION`).

## 3. Yang dikerjakan, per folder dan file

### `services/decision/policy/`
- **`suppression.py` (diedit).** Ditambah `UNRESOLVED_COMPLAINT_STATUSES` dan `has_unresolved_complaint(customer_id, tickets)`: satu sumber definisi "keluhan aktif" (`OPEN_SEVERE`, `OPEN_MILD`, `IN_PROGRESS`). `None` (sumber belum tersambung) berarti tidak ada keluhan, tidak ditebak; tiket pelanggan lain diabaikan.

### `services/decision/nba/`
- **`evaluator.py` (diedit).** Empat aturan di §1. `check_business_eligibility` mendapat parameter opsional `has_active_complaint` (default `False`, sehingga pemanggil lama tidak berubah). Komentar "penyimpangan yang disengaja" diganti catatan konformansi.
- **`engine.py` (diedit).** `evaluate()` menghitung `has_unresolved_complaint` dan meneruskannya lewat `_evaluate_candidates`. Alur suppression tidak diubah: keluhan `OPEN_SEVERE` tetap diputus ke `COMPLAINT_RESOLUTION` sebelum kandidat dievaluasi.
- **`catalogue.py` (diedit).** Teks kelayakan (HIGH saja, NEW, propensity ≥ 0,6, keluhan aktif). Kontrak `K-06` tidak memuat teks ini, jadi tidak ada file kontrak yang diubah.
- **`context_factors.py` (diedit).** Memakai definisi bersama dari `suppression.py`, sehingga pemicu RM dan faktor `UNRESOLVED_COMPLAINT` tidak bisa berbeda (dijaga test).

### `tests/decision/`
- **`test_bab4_conformance.py` (baru, 29 test).** Batas HIGH/VERY_HIGH, GOLD vs PLATINUM, EDUCATION per lifecycle, batas propensity 0,59/0,6 dan jendela 15/16 hari, semua status keluhan, keluhan pelanggan lain, prioritas `OPEN_SEVERE`, dan kesamaan definisi RM dengan faktor konteks.
- **Diperbarui karena mengunci aturan lama:** `test_evaluator.py` (OCCASIONAL EDUCATION kini tidak eligible), `test_lifecycle_matrix.py` (OCCASIONAL = `NO_ACTION`; test ini membaca tabel di `target_definitions.md`), `test_cross_segment_matrix.py` dan `test_context_factors.py` (RENEWAL diberi `propensity_renew=0,7`).
- **Fixture kanonik diganti:** pelanggan contoh (skor 0,92, VERY_HIGH) tidak lagi layak retention menurut Bab 4, sehingga dipakai pelanggan HIGH yang valid (skor 0,7). Diubah di `test_nba_serving.py`, `test_campaign_pipeline.py`, `test_e2e_decision_flow.py`, `test_nba_input_contract.py`, dan di demo. Dua test yang hanya memaku angka fixture lama (0,92) diubah ke 0,7. EV contoh menjadi Rp 1.630.000 (sebelumnya Rp 2.158.000). Ini perubahan data uji, bukan pelemahan test. Asersi yang berubah hanya yang mengunci aturan lama, dan diganti dengan kebalikannya yang sesuai Bab 4 (mis. OCCASIONAL EDUCATION menjadi tidak eligible); tidak ada asersi yang dilonggarkan atau dihapus tanpa pengganti.

### `docs/christ_business/`
- **`approved/target_definitions.md`:** §3.1 matriks (AT_RISK = HIGH; OCCASIONAL = `NO_ACTION`; lintas segmen dan NEW), §3.2.A/B/C/D ditulis ulang menjadi "direvisi 29 Nov", §8 dan riwayat revisi disesuaikan.
- **`approved/GATE_A_REVIEW_REQUEST_2026-11-19.md`:** baris D3 dan tabel jawaban mentor.
- **`integration/D5_NBA_INPUT_CONTRACT.md`:** tabel syarat per aksi. **`integration/JAWABAN_P1_P8_ISSUE70_CHRIST.md`**, **`integration/UI_SCORE_STATES_SPEC.md`** (contoh EV), **`demo/UAT_PLAN.md`**.
- **`demo/run_demo.py`, `demo/uat_dry_run.py`:** profil contoh memakai pelanggan HIGH (UAT-01 dan UAT-10 service-level memakai pelanggan yang sama).
- **`reference/catatan6.md`**: file ini.

## 4. Kesalahan yang saya buat dan perbaiki di tengah jalan

Saat mengedit matriks di `target_definitions.md`, pencarian pertama menemukan baris **definisi segmen** `| Occasional | `OCCASIONAL` |`, bukan baris matriks, lalu menimpanya. Test matriks yang membaca tabel itu gagal dan memperlihatkannya. Baris dipulihkan dari zip asli dan diverifikasi **berdasarkan isi baris** (nomor baris tidak bisa dipakai karena sudah bergeser oleh edit sebelumnya): baris definisi utuh, dan satu-satunya baris asli yang berbeda adalah yang memang sengaja diubah pada putaran 26-29 Nov. Disarankan Christ melihat `git diff` bagian itu sebelum push.

## 5. Verifikasi

| Pemeriksaan | Hasil |
|---|---|
| `pytest tests` (tanpa `tests/integration`, sqlite seperti CI) | **1814 passed** (1785 + 29 baru) |
| `pytest tests/decision` | 997 passed |
| `pytest docs/christ_business/reference/test` | 107 passed |
| `ruff check .`, `black --check .` (black 25.12, rentang CI), `mypy services api worker` | bersih |
| **Mutation check** (mengembalikan tiap aturan ke versi lama satu per satu) | 4 dari 4 mutasi **tertangkap** test baru; `evaluator.py` dipulihkan dan terverifikasi |
| `run_demo.py` | exit 0; tetap menghasilkan keputusan bermakna (RETENTION, NO_ACTION, COMPLAINT_RESOLUTION) |
| `uat_dry_run.py` | 11 PASS, 3 TERHALANG, 0 FAIL (tidak berubah) |
| Kode di luar area Christ | tidak diubah; tidak ada kode James/Marvin/Moses yang menyebut aturan kelayakan lama |

## 6. Catatan untuk rekan (tanpa menyentuh file mereka)

**Moses**
- `propensity_renew` kini menentukan `RENEWAL_REMINDER`. Tanpa produser yang disetujui, pengingat tidak menyala. Itu perilaku benar (fail-closed), tetapi demo atau UAT yang menunjukkan pengingat renewal butuh nilai itu.
- Pelanggan GOLD VERY_HIGH dan OCCASIONAL kini `NO_ACTION`; bila ada metrik atau laporan segmen yang mengharapkan aksi untuk mereka, sesuaikan.

**James**
- Tidak ada perubahan di `api/` atau `worker/`. Feed keluhan yang tersambung kini juga memengaruhi `RELATIONSHIP_MANAGER_CONTACT` (keluhan tidak severe), bukan hanya `COMPLAINT_RESOLUTION` dan faktor konteks. Kirim `None` bila belum tersambung, `[]` bila tersambung dan kosong.

**Marvin**
- Tidak ada perubahan field respons. Aksi `RETENTION_OUTREACH`/`EDUCATION` akan lebih jarang muncul; contoh EV di spesifikasi UI diperbarui (Rp 1.630.000).

## 7. Yang perlu Christ lakukan

1. **Tanyakan WIN_BACK ke Gio** (belum diubah). Draf:
   > Kak Gio, retention, education, renewal, dan RM sudah kami sesuaikan dengan Bab 4. Satu hal lagi: Bab 4 menulis WIN_BACK untuk "91-180 hari", sedangkan Bab 1 menetapkan DORMANT = 181-365 hari (91-180 = AT_RISK). Kalau kami ikuti Bab 4, WIN_BACK ditawarkan ke pelanggan AT_RISK yang juga mendapat retention. Mana yang Kakak pilih: tetap DORMANT 181+ (Bab 1), atau 91-180 (Bab 4)?
2. **Lihat `git diff`** `target_definitions.md` sebelum push (§4).
3. Push file kumulatif; gunakan `black>=24,<26`; tidak ada file di luar area Christ.
4. Jangan mengisi approver/tanggal dokumen sebelum semua butir dijawab tertulis oleh Gio.

## 8. Yang sengaja tidak dilakukan
- Tidak mengubah `WIN_BACK_OFFER` (menunggu jawaban Gio atas kontradiksi Requirement).
- Tidak mengisi `propensity_renew` atau nilai bisnis apa pun; ambang 0,6 adalah placeholder yang sudah ada (UPSELL) dan ditandai PROVISIONAL.
- Tidak melonggarkan atau menghapus asersi test untuk membuatnya hijau (asersi aturan lama diganti kebalikannya, bukan dibuang).
- Tidak mengubah kode di luar area Christ.
