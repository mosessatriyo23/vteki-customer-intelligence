# Pengisian alasan bertahap (reason_taxonomy A5/A7) — ukur ulang 29 November 2026

**Pemilik:** Moses. **Status:** development; taxonomy `christ-reason-taxonomy-1.5-draft` dan ambang 0,05 belum disetujui mentor. Bukan klaim kepatuhan FRD.

## Yang diimplementasikan

- `services/data/models/reason_display.py` (fungsi murni): fitur yang diobservasi digabung per konsep (`RECENCY`, `FREQUENCY`, `SPEND`, `TENURE`) dengan menjumlahkan kontribusi log-odds. Kedua arah dihitung.
- Daftar dasar = konsep kuat (|jumlah| ≥ 0,05) + faktor konteks (`BUSINESS_RULE`). Kalau jumlahnya sudah ≥ 3, tidak ada tambahan.
- Kalau < 3: tambah konsep lemah dengan penanda "Pengaruhnya kecil terhadap skor.". Kalau masih kurang, tambah rincian jendela waktu dari konsep yang sudah tampil, dengan penanda rincian. Berhenti tepat di 3.
- Fitur yang di-impute tidak pernah tampil. Kontribusi nol bukan pengaruh. Konsep yang jendela-jendelanya saling meniadakan tidak ditampilkan. Kalau tetap < 3: `reasons_below_minimum = true` beserta kalimat A8. Skor tidak ditolak.
- `prediction_contract` naik ke `prediction-contract-dev-v4`, menambah `reason_display` dan `reasons_below_minimum`. `reason_codes` lama, status kontrak, `approved=false`, dan `serving_ready=false` tidak berubah.

## Hasil ukur ulang (data development, cutoff 2026-09-06)

Input: `artifacts/predictions/churn_reasons_dev_20260906/reasons.json` (50.640 prediksi). Output baru (tidak menimpa yang lama; versi `_r2` memakai teks final setelah review): `artifacts/predictions/churn_contract_dev_20260906_v4_staged_reasons_r2/`. Folder `..._v4_staged_reasons/` adalah percobaan awal dan tidak dipakai.

| Ukuran | Jumlah | Persen |
|---|---:|---:|
| Konsep kuat saja ≥ 3 | 41.402 | 81,8% |
| ≥ 3 alasan setelah pengisian bertahap | 50.640 | 100% |
| Tepat 3 alasan | 31.504 | 62,2% |
| 4 alasan (empat konsep kuat) | 19.136 | 37,8% |
| `reasons_below_minimum` | 0 | 0% |

Catatan:
- Angka 82,6% (41.830) di dokumen lama memakai pengelompokan berbeda: jendela pendapatan dihitung terpisah, dan konsep diambil dari kode di atas ambang, bukan jumlah per konsep. Angka 81,8% di sini mengikuti A5.
- Faktor konteks **tidak** ikut dalam ukuran ini karena feed kelayakan/komplain belum tersambung pada data offline.
- Semua status kontrak tetap `SCHEMA_PARTIAL`; hasil ini tidak membuat skor siap dipakai.

## Reproduksi

```powershell
.venv\Scripts\python.exe -m pytest tests/data/test_reason_display.py tests/data/test_prediction_contract.py -q
```
