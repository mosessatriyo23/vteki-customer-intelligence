# Catatan Pengerjaan 8 — Christ (Orang 2: Decisioning, Activation & Measurement)

Lanjutan `catatan7.md`. Dikerjakan 3 Desember 2026, menindaklanjuti audit minggu 1 sampai akhir dan jawaban tertulis mentor (Kak Gio) atas permintaan konfirmasi.

**Aturan kerja:** hanya `docs/christ_business/`, `tests/decision/`, dan `contracts/` (K-06 sampai K-11 memang milik Christ menurut panduan; yang ditambah hanya satu file manifest, tidak ada kontrak yang diubah). Tidak ada perubahan kode produksi (`services/`, `api/`, `worker/`, `web/`, `migrations/`).

**Tentang tanggal:** catatan putaran sebelumnya memakai perkiraan tanggal dari jam sandbox saya. Tanggal sebenarnya (WIB) adalah 3 Desember 2026, sehingga **pengumpulan 4 Desember adalah besok**, bukan tiga hari lagi seperti yang saya sebut.

---

## 1. Jawaban mentor dan statusnya

| # | Pertanyaan | Jawaban Kak Gio | Status |
|---|---|---|---|
| 1 | Persetujuan `target_definitions.md` v1.5 dan `reason_taxonomy.md` | "boleh di setujui" | **Dicatat: Gate A DISETUJUI** |
| 2 | Pembekuan kontrak K-06 s/d K-11 (Gate 2) | "Boleh dan Wajib"; perubahan minor/mayor wajib melalui Change Request (CR) | **Dikerjakan: baseline INTG-v1.0 FROZEN** |
| 3 | Jadwal sesi UAT dan tanda tangan lampiran | "nanti dibicarakan lagi" | **Menunggu** |
| 4a | Tafsir CLV "Gross Revenue" | "sudah sangat sesuai" | Dicatat di dokumen |
| 4b | "12 kontrak" di panduan | K-01 s/d K-05 dan K-12 sudah dikerjakan Moses | Dicatat: kontrak lengkap |

**Cakupan persetujuan (penting):** persetujuan berlaku untuk dokumen **sebagaimana tertulis**. Label USULAN, PROVISIONAL, dan PENDING di dalamnya **tidak berubah**. Butir data atau pilihan bisnis yang sengaja dikosongkan (tabel Retention Factor dari Moses, jendela konversi per aksi, minimum lift, `replenishment_cycle_days`, data kategori dan tier membership, acceptance test K-09) tetap PENDING dan tidak dianggap ditutup. Tulisan "persetujuan" tidak boleh dibaca lebih luas dari itu.

**Bukti:** jawaban Gio sampai kepada saya lewat pesan yang kamu teruskan, bukan langsung. Karena itu dokumen mengutipnya dan menyebut "tangkapan layar disimpan Christ". **Simpan tangkapan layar pesan Kak Gio**, dengan tanggalnya terlihat.

**Tanggal persetujuan:** saya isi 3 Desember 2026 (tanggal pesan menurut waktu WIB). Kalau tanggal di tangkapan layarmu berbeda, ubah di `target_definitions.md` (header dan §8), `reason_taxonomy.md`, `GATE_A_REVIEW_REQUEST`, `INTG_v1.0_BASELINE.md`, dan `contracts/INTG-v1.0.manifest.json` (`frozen_on`).

## 2. Hasil audit yang kini berubah

Dari audit 6 butir "belum selesai", dua tertutup oleh jawaban Gio:

| Butir audit | Sebelum | Sekarang |
|---|---|---|
| Gate A belum ditandatangani | Terbuka | **Selesai** |
| Baseline INTG-v1.0 (Gate 2) tanpa bukti | Terbuka | **Selesai** (manifest + test + dokumen) |
| UAT resmi belum dijalankan | Terbuka | Terbuka (jadwal menunggu Gio) |
| CI hijau 100% belum terverifikasi | Terbuka | Terbuka (cek GitHub Actions) |
| Feed consent/komplain/kelayakan/produk belum tersambung (James) | Terbuka | Terbuka |
| Model riil belum direview dan diberi izin (Moses) | Terbuka | Terbuka |

## 3. Yang dikerjakan, per folder dan file

### `docs/christ_business/approved/`
- **`target_definitions.md` (diedit).** Header: status v1.5 **DISETUJUI**, "Disetujui oleh" dan tanggal diisi dengan kutipan pesan Gio; versi menjadi "v1.5 (disetujui)". Status horizon 90 hari menjadi "dikonfirmasi mentor"; tafsir CLV dicatat "dikonfirmasi mentor"; §1.3 "menunggu penerimaan mentor" menjadi "diterima mentor"; §8 ditulis ulang (Gate A disetujui, riwayat jawaban mentor per butir, daftar butir yang tetap PENDING); riwayat revisi v1.5 ditambah baris persetujuan. Tidak ada perubahan isi aturan.
- **`reason_taxonomy.md` (diedit).** Status "Persetujuan mentor: DISETUJUI"; dua baris di §10 menjadi "Diterima/Disetujui".
- **`GATE_A_REVIEW_REQUEST_2026-11-19.md` (diedit).** Keputusan akhir dan status DISETUJUI.
- **`INTG_v1.0_BASELINE.md` (baru).** Catatan pembekuan: kutipan keputusan mentor, cakupan (K-06 s/d K-11 milik Christ; K-01 s/d K-05 dan K-12 milik Moses), bukti kesiapan, prosedur Change Request lengkap (kapan wajib, klasifikasi minor/mayor, 6 langkah), templat CR, cara menghitung ulang hash, dan riwayat baseline.

### `contracts/`
- **`INTG-v1.0.manifest.json` (baru).** Penanda baseline FROZEN, pemberi persetujuan, kebijakan perubahan, dan SHA-256 enam kontrak. **Tidak ada file kontrak yang diubah.** Hash dihitung atas **JSON kanonik**, bukan byte mentah, karena lingkunganmu Windows (CRLF) sedangkan CI Linux (LF); hash byte mentah akan berbeda di dua tempat itu dan memutus CI.

### `tests/decision/`
- **`test_contract_baseline_frozen.py` (baru, 16 test).** Manifest menyatakan FROZEN; keenam kontrak tercatat; setiap file `K-06..K-11` di folder tercatat di manifest; hash tiap kontrak cocok; dan ketahanan metode hash (line ending, indentasi, urutan kunci tidak mengubah hash; perubahan isi mengubahnya).
- **Uji perilaku nyata (bukan hanya baca kode):** (1) mengubah isi K-07 → test **gagal** (benar); (2) mengubah K-07 menjadi CRLF dan indentasi 4 spasi → test **tetap lulus** (benar); (3) file `K-01_*.json` milik Moses muncul di `contracts/` → test **tetap lulus**, sehingga merge Moses tidak memutus CI; (4) file `K-08_*` tambahan yang tidak tercatat → test **gagal** (benar). Semua file uji dihapus dan K-07 dipulihkan utuh.

### `docs/christ_business/integration/`
- **`JAWABAN_P1_P8_ISSUE70_CHRIST.md` (diedit).** P7 dan teks #70 diperbarui: dokumen disetujui mentor 3 Des. P1, P3, P4, P5 tetap usulan di dokumen jawaban ini (tidak disetujui terpisah).

### `docs/christ_business/reference/`
- **`catatan8.md`**: file ini.

## 4. Catatan untuk rekan (tanpa menyentuh file mereka)

**Moses**
- Gate A sudah disetujui. Panduan minggu 1 mengaitkan persetujuan dengan pembukaan `training_ready=true`; di kodemu flag itu masih di-hardcode `False`. Keputusan membukanya ada padamu. Perhatikan bahwa §2.3 `target_definitions.md` menyatakan CLV scoring belum final sebelum tabel Retention Factor ada (butir itu tetap PENDING dan milikmu).
- K-01 s/d K-05 dan K-12 belum ada di salinan repo yang saya periksa. Setelah masuk `main`, tambahkan ke manifest `contracts/INTG-v1.0.manifest.json` lewat CR (prosedur dan templat di `INTG_v1.0_BASELINE.md`). Test penegak tidak akan gagal bila file-mu muncul lebih dulu.

**James**
- K-11 beku. Menyelaraskan `api/audit.py` dengan bentuk K-11 (objek `actor`, `action`, `entity`, `status`) **bukan perubahan kontrak** dan tidak butuh CR. Mengubah K-11 agar cocok dengan kolom database **adalah perubahan kontrak** dan wajib CR.

**Marvin:** tidak ada perubahan.

## 5. Yang perlu Christ lakukan (pengumpulan besok)

1. **Simpan tangkapan layar** pesan Kak Gio yang menyetujui, dan pastikan tanggalnya sama dengan yang tertulis di dokumen.
2. **Push** zip kumulatif (hanya file di §3). Gunakan `black>=24,<26`. **Hapus `christ_update_putaran7_kumulatif_2026-11-30.zip` dari folder proyek** (ada di root repo), atau tambahkan ke `.gitignore`, supaya tidak ikut ter-commit.
3. **Cek GitHub Actions** setelah push; saya tidak bisa melihatnya.
4. **Jadwal UAT dan tanda tangan lampiran:** Gio menjawab "nanti dibicarakan lagi". Dengan pengumpulan besok, tanyakan hari ini kapan, karena itu satu-satunya butir dengan ketergantungan pada orang lain yang belum punya jawaban. Rencana B tetap berlaku: dokumentasikan dry run (11 PASS, 3 TERHALANG) apa adanya.
5. **Dokumen akhir** (Lampiran dan handoff) belum ada; dengan waktu yang tersisa, prioritaskan `FINAL_HANDOFF_CHRIST.md` dan Lampiran M.

## 6. Verifikasi

| Pemeriksaan | Hasil |
|---|---|
| `pytest tests/decision` | 1021 passed (1005 + 16 baru) |
| `pytest tests` (tanpa `tests/integration`, sqlite seperti CI) | 1875 passed |
| `ruff check .`, `black --check .` (black 25.12, rentang CI), `mypy services api worker` | bersih |
| Hash manifest vs skrip yang tertulis di dokumen | cocok untuk keenam kontrak |
| Diff terhadap zip terbaru | hanya file di §3, semuanya di area Christ (`contracts/` hanya satu file baru) |

## 7. Yang sengaja tidak dilakukan
- Tidak mengubah isi kontrak K-06 sampai K-11 (hanya mencatat hash).
- Tidak menghash atau mengklaim kontrak K-01 s/d K-05 dan K-12 (belum ada di salinan saya).
- Tidak menghapus label PENDING di `target_definitions.md`; persetujuan tidak menutup butir data/bisnis.
- Tidak mengubah kode produksi, dan tidak menyentuh file orang lain.
