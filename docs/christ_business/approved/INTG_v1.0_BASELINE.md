# Baseline Kontrak Integrasi INTG-v1.0 (Gate 2)

**Status:** **FROZEN** · **Tanggal pembekuan:** 3 Desember 2026 · **Pemilik K-06 s/d K-11:** Christ (Orang 2)
**Disetujui oleh:** Kak Gio (Mentor V-TEKI), melalui pesan tertulis yang diteruskan Christ (tangkapan layar disimpan Christ).
**Manifest dan penegak:** `contracts/INTG-v1.0.manifest.json` dan `tests/decision/test_contract_baseline_frozen.py`.

---

## 1. Keputusan mentor

> "Pembekuan Kontrak (Gate 2) Boleh dan Wajib. Kontrak integrasi K-06 sampai K-11 yang telah divalidasi dan lulus tes secara resmi menandai dicapainya Gate 2 (Baseline INTG-v1.0 Frozen pada Minggu 4). Setelah resmi dibekukan, skema ini terkunci sebagai acuan integrasi tim dan setiap perubahan minor/mayor wajib melalui prosedur formal Change Request (CR)."

Dua konsekuensinya: (1) K-06 sampai K-11 kini **terkunci** sebagai acuan integrasi seluruh tim; (2) **tidak ada perubahan, sekecil apa pun maknanya, tanpa CR** (§4).

Catatan jujur tentang jadwal: panduan menargetkan Gate 2 pada Minggu 4. Pembekuan resmi baru tercapai pada 3 Desember 2026, saat mentor menyetujuinya; isi kontrak sendiri sudah selesai dan lulus tes sebelum itu.

## 2. Cakupan

| ID | File | Fungsi | Pemilik |
|---|---|---|---|
| K-06 | `contracts/K-06_action_catalogue.json` | Katalog aksi (10 aksi bisnis + `NO_ACTION`) | Christ |
| K-07 | `contracts/K-07_decision_record.json` | Catatan keputusan NBA | Christ |
| K-08 | `contracts/K-08_campaign_identifier.json` | Identitas kampanye dan jendela 30/14 hari | Christ |
| K-09 | `contracts/K-09_outcome_definition.json` | Definisi hasil konversi (gross ke net) | Christ |
| K-10 | `contracts/K-10_consent_contract.json` | Kontrak consent | Christ |
| K-11 | `contracts/K-11_audit_event_contract.json` | Kontrak audit event dan `X-Correlation-ID` | Christ |
| K-01 s/d K-05, K-12 | (dikerjakan Moses) | Kontrak sisi data dan model | **Moses** |

**K-01 s/d K-05 dan K-12 sengaja di luar manifest ini.** Mentor mengonfirmasi (3 Des 2026) bahwa keenamnya sudah dikerjakan Moses, tetapi file-nya belum ada di salinan repo yang diperiksa Christ, sehingga tidak saya hash atau klaim. Setelah ada di `main`, Moses menambahkannya ke manifest lewat CR (§4). Panduan menyebut "12 kontrak"; jumlah itu kini jelas: K-01 sampai K-12.

## 3. Bukti kesiapan (kondisi saat dibekukan)

| Pemeriksaan | Hasil |
|---|---|
| Validitas skema (JSON Schema) | Keenam kontrak valid |
| Field wajib sesuai panduan | Lengkap (K-06 aksi, kanal, band, paket fakta; K-07 keputusan, kandidat, pemeriksaan, alasan, korelasi; K-08 jendela 30 dan 14 hari; K-09 empat jenis konversi dan jalur gross ke net; K-10 hierarki consent; K-11 `X-Correlation-ID`) |
| Divalidasi terhadap keluaran nyata | K-06 terhadap katalog yang diekspor, K-07 terhadap keputusan engine, K-10 terhadap consent, K-11 terhadap audit event lapisan keputusan (`tests/decision/`) |
| Hash baseline | SHA-256 atas JSON kanonik, tercatat di manifest |

**Yang tidak berubah karena pembekuan:** K-11 belum ditegakkan terhadap audit event milik API (`api/audit.py` memakai kolom `actor_id`, `entity_type`, `path`, sedangkan K-11 memakai objek `actor`, `action`, `entity`, `status`). Menyelaraskan implementasi API dengan K-11 **bukan perubahan kontrak** dan tidak butuh CR. Sebaliknya, mengubah K-11 agar cocok dengan bentuk database **adalah perubahan kontrak** dan wajib CR.

## 4. Prosedur Change Request (CR)

**Kapan wajib:** setiap perubahan **isi** pada kontrak beku: menambah, menghapus, atau mengubah field, tipe, enum, `required`, nilai default, batasan, atau deskripsi yang mengubah makna. Perubahan yang hanya mengubah spasi, indentasi, urutan kunci, atau line ending **bukan perubahan** (hash dihitung atas JSON kanonik) dan tidak butuh CR.

**Klasifikasi dan versi:**

| Jenis | Contoh | Versi baseline baru |
|---|---|---|
| **Minor** | Menambah field opsional atau nilai enum yang kompatibel mundur | `INTG-v1.1` |
| **Mayor** | Menghapus atau mengubah tipe/makna field, menambah field `required`, menghapus nilai enum | `INTG-v2.0` |

**Langkah:**
1. **Ajukan CR** memakai templat §5 (pemohon: pemilik kontrak atau pemakainya).
2. **Analisis dampak:** siapa produsen dan konsumen kontrak itu (Moses, James, Marvin, Christ), dan apa yang harus berubah di tiap sisi.
3. **Persetujuan mentor secara tertulis** atas CR.
4. **Implementasi dalam satu PR:** ubah kontrak, perbarui produsen dan konsumen, dan perbarui test.
5. **Perbarui baseline:** naikkan versi di manifest, hitung ulang hash (§6), dan tambahkan baris di riwayat §7.
6. Test penegak (`test_contract_baseline_frozen.py`) gagal sampai langkah 5 selesai. Itu disengaja: ia memaksa perubahan lewat CR.

## 5. Templat CR

| Field | Isi |
|---|---|
| ID CR | `CR-INTG-001` (urut) |
| Tanggal | |
| Pemohon | |
| Kontrak terdampak | mis. K-07 |
| Jenis | Minor / Mayor |
| Perubahan | Sebelum: … / Sesudah: … |
| Alasan | |
| Dampak (produsen dan konsumen) | |
| Kompatibel mundur? | Ya / Tidak (bila tidak: rencana migrasi) |
| Rencana pengujian | |
| Persetujuan mentor | Nama, tanggal, bukti (pesan tertulis) |
| Versi baseline baru | |

## 6. Cara menghitung ulang hash

Dari root repo, setelah CR disetujui dan kontrak diubah:

```
python - <<'PY'
import json, hashlib, pathlib
m = json.loads(pathlib.Path("contracts/INTG-v1.0.manifest.json").read_text(encoding="utf-8"))
for c in m["contracts"]:
    obj = json.loads(pathlib.Path("contracts", c["file"]).read_text(encoding="utf-8"))
    raw = json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    print(c["id"], hashlib.sha256(raw).hexdigest())
PY
```

Salin hash baru ke manifest, ubah `baseline` dan `frozen_on`, lalu jalankan `python -m pytest tests/decision/test_contract_baseline_frozen.py`.

## 7. Riwayat baseline

| Baseline | Tanggal | Perubahan | CR |
|---|---|---|---|
| `INTG-v1.0` | 2026-12-03 | Pembekuan awal K-06 s/d K-11 (Gate 2) atas persetujuan mentor | (tidak ada; pembekuan awal) |
