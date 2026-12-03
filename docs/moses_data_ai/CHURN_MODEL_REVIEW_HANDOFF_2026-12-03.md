# Paket handoff review independen model churn — 3 Desember 2026

**Status review: PENDING.** Belum ada reviewer independen, keputusan, atau izin pakai yang tercatat untuk `moses-fitted-churn-dev-1.0`. Review tidak dapat dipenuhi oleh akun demo, data/skor `SINTETIS-*`, run lokal yang lulus test, atau review kode. Reviewer harus orang yang berwenang dan **berbeda dari penulis model**. Detail temuan ada di [audit](CHURN_MODEL_AUDIT_2026-12-03.md).

## Artefak yang harus diterima reviewer

> **Status pengiriman: BELUM DIKIRIM.** Dokumen ini adalah **persiapan handoff/inventaris**, bukan bukti yang sudah diterima.
> - **Ada di repo (commit ini):** teks audit dan handoff, `scripts/verify_churn_artifacts.py`, tesnya, dan kode sumber yang dirujuk.
> - **Hanya lokal, tidak ada di repo:** semua artefak pada tabel di bawah dan data rebuild `inbound/`. `.gitignore` mengecualikan `artifacts/` dan `inbound/`.
> - Perintah verifikasi di bawah **tidak dapat direproduksi dari checkout bersih**. Artefak harus dikirim lewat saluran terkontrol berizin beserta checksum, lalu penerimaannya dicatat.
> - Penerimaan oleh reviewer/James: **PENDING**. ZIP `SINTETIS-demo100` adalah paket data sumber, bukan bukti model.

Hash di bawah dibaca dari manifest dan dicocokkan ulang ke bytes lokal pada 3 Desember 2026 (kecuali diagnostik, lihat catatan di barisnya).

| Artefak | Path | SHA-256 |
|---|---|---|
| Parameter model JSON (bukan model serving) | `artifacts/models/churn_fitted_dev_20261119_verified/model_parameters.json` | `07026721f181a09f66e71c86b7b9986b6766b7514e0e41b732b1504b49e539d6` |
| Evaluasi holdout | `artifacts/models/churn_fitted_dev_20261119_verified/evaluation.json` | `7732c1c889ed5e5af3c45847d8d311ec19dde283204161b8460d9b67fd65eca7` |
| Prediksi holdout | `artifacts/models/churn_fitted_dev_20261119_verified/holdout_predictions.json` | `dbbe84ff7f4744cec7da7e6831582a9440030632491b6a88fcffeaec4be24c0b` |
| Diagnostik bootstrap/ECE | `artifacts/models/churn_diagnostics_20261119/diagnostics.json` | `3c814d1f4e2d5a3e61da24e5a03e1c4cfdd6353340526904df78455b8bcb0c46` (dari manifest; tidak dicocokkan ulang dalam sesi ini) |
| Eksperimen kalibrasi terpisah | `artifacts/models/churn_calibration_20261119/calibration_evaluation.json` | `b56ad371d01e38ab8a53c4c9a9478c6d55805b48b865684668be72d087419136` |
| Prediksi offline 6 Sep | `artifacts/predictions/churn_offline_dev_20260906/predictions.json` | `03b752f7fdab6db1637cd2066d39143c3f49fca7cffd1a284bc12186cc16865f` |
| Atribusi alasan | `artifacts/predictions/churn_reasons_dev_20260906/reasons.json` | `deff14ed1ea958ead2ff5b9bd439830bd946be77ab70a7f4cc7698b14c0bc088` |
| Record K-04 usulan | `artifacts/predictions/churn_contract_dev_20260906_v4_staged_reasons_r2/records.jsonl` | `a1e283d9a8b1faf785a0cc95eae68d68228d0e8cc27b3240d4f47da7ba1aefb1` |

Sertakan juga manifest di folder masing-masing, `artifacts/models/christ_v12_20261119/model_manifest.json` (input/label/training rows), kode `services/data/models/{labels,churn_experiment,churn_inference,churn_reasons,prediction_contract,prediction_review}.py`, `contracts/K-04_prediction_record.json`, [model card](MODEL_CARD_FITTED_CHURN_DEV_1_0.md), dan [temuan kalibrasi](CALIBRATION_FINDING_DEV_2026-11-19.md).

## Perintah verifikasi yang sudah dijalankan

Dari root repo, offline, tanpa DB/network/kredensial:

```powershell
.venv\Scripts\python.exe scripts/verify_churn_artifacts.py artifacts/predictions/churn_contract_dev_20260906_v4_staged_reasons_r2
```

Hasil 3 Desember 2026: `rows=50640`, `hash_matches=true`, `SCHEMA_PARTIAL=50640`, band LOW/MEDIUM/HIGH/VERY_HIGH `37378/11952/1306/4`, `with_prediction_id=0`, `null_valid_until=50640`; alasan status `MISSING_PREDICTION_ID`, `MISSING_PRODUCER_EXPIRY`, `UNAPPROVED_TAXONOMY`, `UNCALIBRATED`, `MISSING_BUSINESS_TEXT` masing-masing 50640, `FEWER_THAN_3_REASON_CODES` dan `INSUFFICIENT_EXPLANATION` masing-masing 499. Script hanya membaca dan keluar kode 1 bila hash tidak cocok. `null_valid_until` menghitung field yang kosong maupun yang tidak ada. Script ini hanya memeriksa checksum dan menghitung isi; ia **tidak** menegakkan JSON Schema, nilai yang disetujui, atau status persetujuan model.

Juga dijalankan pada sesi ini: pencocokan `output_sha256` manifest dengan bytes lokal untuk folder eksperimen fitted, kalibrasi, prediksi offline, reasons dan kontrak (semua `MATCH`); validasi JSON Schema `contracts/K-04_prediction_record.json` atas 50.640 record dengan `jsonschema` Draft7 + `FormatChecker` (0 kesalahan); dan `services.data.models.prediction_review.validate_prediction_import` (diterima sebagai impor review non-serving). Test terfokus:

```powershell
$env:DATABASE_URL='sqlite://'; .venv\Scripts\python.exe -m pytest tests/test_verify_churn_artifacts.py tests/data/test_churn_experiment.py tests/data/test_churn_inference.py tests/data/test_churn_calibration.py tests/data/test_prediction_contract.py tests/data/test_prediction_review_contract_status.py tests/contracts/test_data_contracts_k01_k05.py -q
```

Hasil: `168 passed`. Melatih ulang dari `inbound/` **tidak** dijalankan pada sesi ini; perintah rebuild historis ada di dokumen progress/model card dan perlu dijalankan ke folder output baru oleh reviewer bila reproduksi penuh diwajibkan.

## Yang harus diputuskan reviewer

1. Apakah definisi label/cohort 90 hari, termasuk rekonsiliasi event-only vs NEVER_TRANSACTED, dapat diterima.
2. Apakah leakage boundary, holdout kronologis, dan reuse pelanggan antar-cutoff cukup untuk tujuan yang diminta.
3. Apakah metrik sintetis yang tercatat cukup untuk tujuan terbatas yang diminta; bukan menyatakan model pemenang atau performa nyata.
4. Apakah skor mentah boleh dipakai sebagai urutan risiko; kalibrasi yang ada tidak menggeneralisasi.
5. Band dan threshold bisnis, sumber `prediction_id`, aturan `valid_until`, taxonomy/teks alasan, dan izin pakai per run. Masing-masing butuh pemilik dan bukti; kosong tidak boleh diisi demi gate.
6. Keputusan akhir: setujui untuk penggunaan terbatas tertentu, minta perubahan, atau tolak — beserta nama/peran reviewer, tanggal, scope dan bukti di sistem yang sah.

## Lingkup persetujuan yang sudah ada

Dokumen target dan taksonomi Christ saat ini (`docs/christ_business/approved/target_definitions.md`, `reason_taxonomy.md`) dan baseline INTG-v1.0 (`contracts/INTG-v1.0.manifest.json`) memiliki persetujuan yang tercatat, masing-masing dengan lingkupnya sendiri. Persetujuan itu **bukan** review independen, bukan persetujuan model fitted atau run historis ini, bukan rekonsiliasi pemetaan producer dan teks, bukan promosi, dan bukan izin serving. Artefak historis di atas mempertahankan flag aslinya (`approved_taxonomy=false`, `UNAPPROVED_TAXONOMY`, tanpa teks bisnis). Rekonsiliasi terhadap dokumen yang kini disetujui masih **PENDING**. Flag tidak boleh diubah menjadi hijau hanya karena dokumen bisnisnya disetujui.

## Batas yang diketahui

Data sintetis; identitas snapshot diterapkan retrospektif; tidak ada jaminan point-in-time untuk status/refund historis. Tidak ada evaluasi pelanggan nyata, fairness, efek kampanye, registry/promosi otoritatif, reviewer independen, `prediction_id`, expiry producer, kalibrasi tergeneralisasi, rekonsiliasi taxonomy/teks producer terhadap persetujuan bisnis terbaru, atau izin serving untuk run ini. Skor 50.640 baris snapshot tidak sama dengan cohort kampanye eligible.
