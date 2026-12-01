# Catatan Pengerjaan 7 — Christ (Orang 2: Decisioning, Activation & Measurement)

Lanjutan `catatan6.md`. Dikerjakan 30 November 2026, menindaklanjuti jawaban mentor (Kak Gio) soal `WIN_BACK_OFFER`:

> "apakah kamu udah ubah WIN_BACK mengikuti bab 4? coba di cek lagi saja bagaimana code orang lain yang menggunakan WIN_BACK ini, jika orang lain mengikuti bab 4 maka ikuti bab 4 jika mengikuti bab 1 ikuti bab 1"

**Aturan kerja:** hanya `docs/christ_business/` dan `tests/decision/`. Tidak ada perubahan kode produksi pada putaran ini (tidak ada perubahan di `services/`, `api/`, `worker/`, `web/`, `migrations/`, `contracts/`).

---

## 1. Jawaban singkat

**Belum diubah, dan setelah diperiksa memang tidak perlu diubah.** Pihak lain mengikuti **Bab 1**, jadi `WIN_BACK_OFFER` tetap hanya untuk `DORMANT` (recency 181-365 hari). Tidak ada satu pun pihak yang mengikuti Bab 4 untuk jendela ini.

## 2. Bukti: siapa memakai WIN_BACK dan jendelanya

Saya mencari semua pemakaian `WIN_BACK` di luar area Christ (`.py`, `.ts`, `.tsx`, `.json`, `.md`, `.sql`, `.csv`, `.yml`):

| Pihak | Ditemukan | Mengikuti |
|---|---|---|
| **Moses** (kode) `services/data/segmentation/snapshot.py` | Fungsi `lifecycle()`: recency > 180 → `DORMANT`; 91-180 → `AT_RISK` | **Bab 1** |
| **Moses** (dokumen) `rfm_lifecycle_v1.md`, `CAPSTONE_REQUIREMENT_ALIGNMENT.md`, `GATE_AC_CLOSURE_PLAN`, `MOSES_UNBLOCK_HANDOFF` | Menyebut kontradiksi Bab 4 "91-180" vs Bab 1 "181-365"; memutuskan jendela Bab 1 berlaku, WIN_BACK diselaraskan ke DORMANT, retention untuk AT_RISK terpisah | **Bab 1** |
| **James** (`api/`, `worker/`) | Tidak ada pemakaian WIN_BACK atau jendelanya | (tidak ada) |
| **Marvin** (`web/`) | Tidak ada pemakaian | (tidak ada) |
| Kontrak `contracts/*.json` | Hanya daftar ID aksi, tanpa jendela hari | (netral) |
| Generator data (`generator/`) | Trajektori `DORMANT` hanya pola perilaku (1-4 pembelian acak), tanpa ambang hari | (netral) |

Satu-satunya pihak yang memakai jendela itu adalah Moses, dan ia mengikuti Bab 1 baik di kode maupun di dokumen. Menurut aturan Gio ("jika orang lain mengikuti Bab 1, ikuti Bab 1"), hasilnya Bab 1.

**Kode Christ sudah demikian:** aturan WIN_BACK di `evaluator.py` adalah `lifecycle == "DORMANT"` dengan CLV GOLD/PLATINUM dan tanpa penawaran win-back aktif. Jadi tidak ada perubahan kode.

## 3. Yang dikerjakan, per folder dan file

### `tests/decision/test_bab4_conformance.py` (diedit, +8 test)
Kelas baru `TestWinBackFollowsBab1LifecycleWindow`. Test ini **memakai klasifikator Moses langsung** (`services.data.segmentation.snapshot.lifecycle`), bukan angka yang saya tulis sendiri:
- recency 91, 120, 180 → klasifikator memberi `AT_RISK` → WIN_BACK **tidak** eligible;
- recency 181, 200, 365 → `DORMANT` → WIN_BACK eligible (CLV GOLD);
- batas 180 vs 181 berpindah di kedua sisi sekaligus;
- DORMANT tetap butuh CLV GOLD/PLATINUM dan tidak boleh ada penawaran win-back aktif.

Manfaatnya: bila Moses kelak mengubah batas lifecycle, atau aturan WIN_BACK diubah tanpa menyamakan keduanya, test ini gagal dan ketidakcocokan langsung terlihat. **Mutation check:** memperluas WIN_BACK ke `AT_RISK` membuat 5 test gagal (tertangkap); `evaluator.py` dipulihkan dan terverifikasi. Satu bug di test saya sendiri (argumen `EligibilityProfile`) sempat muncul dan diperbaiki sebelum dijalankan.

### `docs/christ_business/approved/`
- **`target_definitions.md` (diedit).** §3.2.F: "diminta konfirmasi dosen" diganti hasil konfirmasi 30 Nov beserta buktinya; §8: tidak ada penyimpangan dari Bab 4 yang tersisa; riwayat revisi v1.5 ditambah "Revisi 30 Nov".
- **`GATE_A_REVIEW_REQUEST_2026-11-19.md` (diedit).** Baris D3 dan tabel jawaban mentor butir (d) diperbarui.

### `docs/christ_business/integration/`
- **`JAWABAN_P1_P8_ISSUE70_CHRIST.md` (diedit).** Butir konfirmasi mentor: WIN_BACK selesai.

### `docs/christ_business/reference/`
- **`catatan7.md`**: file ini.

## 4. Status penyimpangan dari Bab 4 (semua selesai)

| Aturan | Hasil |
|---|---|
| `RETENTION_OUTREACH` | HIGH saja (Bab 4), dikerjakan 29 Nov |
| `EDUCATION` | NEW saja (Bab 4), dikerjakan 29 Nov |
| `RENEWAL_REMINDER` | + `propensity_renew` ≥ 0,6 (Bab 4), dikerjakan 29 Nov |
| `RELATIONSHIP_MANAGER_CONTACT` | + keluhan aktif (Bab 4), dikerjakan 29 Nov |
| `WIN_BACK_OFFER` | **DORMANT 181-365 (Bab 1), mengikuti Moses; tidak diubah** |

Tidak ada penyimpangan dari Requirement yang tersisa di kelayakan aksi.

## 5. Catatan untuk rekan

**Moses:** tidak ada permintaan baru. Jendela lifecycle `lifecycle()` sekarang dijaga satu test di `tests/decision/` yang memanggilnya langsung; bila kamu mengubah batas 90/180/365 atau urutan klasifikasi, test itu akan gagal dan memberi tahu bahwa aturan WIN_BACK harus disamakan. Jangan mengubah nama atau signature `lifecycle()` tanpa kabar.

**James dan Marvin:** tidak ada perubahan.

## 6. Verifikasi

| Pemeriksaan | Hasil |
|---|---|
| `pytest tests/decision` | 1005 passed |
| `pytest tests` (tanpa `tests/integration`, sqlite seperti CI) | 1822 passed (1814 + 8 baru) |
| `ruff check .`, `black --check .` (black 25.12, rentang CI), `mypy services api worker` | bersih |
| Mutation check WIN_BACK ke AT_RISK | tertangkap (5 test gagal), `evaluator.py` terpulihkan |

## 7. Yang perlu Christ lakukan

1. **Balas Kak Gio:** WIN_BACK belum diubah, dan setelah dicek, kode Moses (kode dan dokumen) mengikuti Bab 1, tidak ada kode James/Marvin yang memakainya; jadi WIN_BACK tetap hanya DORMANT (181-365). Draf di balasan pengerjaan ini.
2. Push file kumulatif; gunakan `black>=24,<26`; tidak ada file di luar area Christ.
3. Jangan mengisi approver/tanggal dokumen sebelum Gio menjawab tertulis untuk seluruh butir yang tersisa.

## 8. Yang sengaja tidak dilakukan
- Tidak mengubah kode produksi (WIN_BACK sudah sesuai Bab 1).
- Tidak mengubah kode atau test milik Moses; test baru hanya **memanggil** `lifecycle()` miliknya.
- Tidak mengisi approver/tanggal dokumen.
