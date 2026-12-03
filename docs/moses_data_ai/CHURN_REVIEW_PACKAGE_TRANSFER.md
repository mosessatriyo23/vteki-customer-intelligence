# Transfer paket review churn — 3 Desember 2026

**Paket penuh tetap lokal / belum diterima reviewer.** Subset portabel disertakan dalam PR ini; penerimaan James dan impor runtime belum dikonfirmasi. Paket bukan persetujuan model atau izin serving. Lihat [handoff independen](CHURN_MODEL_REVIEW_HANDOFF_2026-12-03.md).

## Subset portabel di repo

Unduh `fixtures/demo_packages/SINTETIS-churn-review79-20261203.zip` beserta `.sha256`. Ukuran ZIP 12.294 byte; SHA-256 `3543376b077837ecc2091ef97c3314af24330e2ed425e9258ecd52a654c65b91`. Ini hasil `generated-sample`, bukan subset awal `review-sample` lokal. Ekstrak ke folder baru dan gunakan **kedua file dari ZIP yang sama**:

| File | Byte | SHA-256 |
|---|---:|---|
| contract_manifest.json | 4547 | a4a3b0f276bc08cac17599fb4772b6c8d053286e0955b0f418d2f4578b768bcb |
| records.jsonl | 321486 | 9f41adde866ccc6d35bdd347c77d7a062e41bb98cf0ce397c2c5b42f34e5e187 |

Pada form Tinjau Hasil Model pilih kedua file hasil ekstraksi, **bukan ZIP**. JSON body compact setara form 310.905 byte, lulus validator lokal; keberhasilan upload/DB belum diuji. Semua 79 record tetap SCHEMA_PARTIAL. Ini keluaran model development atas data generator, bukan skor demo buatan SINTETIS-A/B/C. Jangan menganggap ID run full-registry cocok dengan subset demo100. Jangan memetakan ulang UUID atau menyetujui identitas demi import.

## Pilihan transfer

1. **Utama: ZIP penuh di luar Git**, melalui saluran terkontrol berizin. ZIP lokal berisi 30 file (554.490.775 byte sebelum kompresi), termasuk seluruh file pada enam folder eksperimen fitted, diagnostics, calibration, predictions offline, reasons, dan kontrak r2 yang dirujuk handoff; juga `christ_v12_20261119/model_manifest.json`, enam modul model yang dirujuk, K-04, verifier beserta tes, audit/handoff/model card/temuan kalibrasi. ZIP 24.052.329 byte; bukan payload impor HTTP.
2. **Review transport kecil (opsional)**: dua file di ZIP subset portabel di atas, bukan pengganti paket penuh atau evaluasi. Tidak perlu membelah atau mengubah `records.jsonl` induk.

Path lokal, checksum paket, dan manifest inventaris diberikan secara privat kepada koordinator; tidak menaruh artefak besar atau path workstation di Git. `transfer_manifest.json` mencatat path relatif, ukuran, SHA-256 setiap file, source commit, dan batas cakupan. `package_checksums.json` mencatat checksum ZIP, manifest transfer, dan subset. SHA-256 ZIP/manifest perlu dikonfirmasi lewat kanal terpisah; checksum saja bukan autentikasi pengirim. ZIP tidak dienkripsi: akses kanal dan penyimpanan harus dibatasi.

Bytes sumber tidak ditulis ulang. ZIP diuji integritasnya; bytes setiap entri dibandingkan dengan checksum sumber, lalu sumber dibaca ulang untuk memastikan tidak berubah saat pengemasan. Manifest di dalam ZIP harus cocok dengan salinan sidecar yang sudah dikonfirmasi. Paket **bukan rebuild mandiri**: tidak memuat `inbound/`, kredensial/environment, seluruh checkout/dependency lock, atau upstream training rows/labels Christ; reviewer perlu checkout pada source commit dan input rebuild terotorisasi secara terpisah.

### Penerima

- Verifikasi ukuran/SHA-256 ZIP dan sidecar terhadap informasi koordinator (`Get-FileHash -Algorithm SHA256`); ekstrak ke direktori baru, bukan menimpa checkout/artefak lama.
- Baca `transfer_manifest.json`; untuk setiap `files` verifikasi `bytes` dan SHA-256 file hasil ekstraksi. Contoh PowerShell dari direktori hasil ekstraksi:

  ```powershell
  $manifest = Get-Content ./transfer_manifest.json -Raw | ConvertFrom-Json
  foreach ($entry in $manifest.files) {
    $file = Get-Item -LiteralPath $entry.path
    if ($file.Length -ne $entry.bytes -or (Get-FileHash -LiteralPath $file.FullName -Algorithm SHA256).Hash.ToLowerInvariant() -ne $entry.sha256) {
      throw "Mismatch: $($entry.path)"
    }
  }
  ```

- Jalankan pemeriksaan offline pada handoff setelah checkout/dependency terotorisasi tersedia. Catat identitas penerima/reviewer, waktu penerimaan, checksum terverifikasi, scope, dan keputusan di sistem sah. Jangan mengisi approval/expiry/ID yang hilang supaya gate terlihat hijau.

## Subset dan kompatibilitas form

Subset lokal yang benar-benar dibuat: **79 baris**, LOW/MEDIUM/HIGH masing-masing 25, VERY_HIGH seluruh 4. Metode deterministik: ambil maksimal 25 baris pertama per band menurut urutan fisik sumber, keluarkan dalam urutan sumber. Ini **quota sample yang bias, bukan random/representatif**, tidak boleh dipakai sebagai metrik evaluasi populasi. Baris terpilih disalin byte-for-byte; manifest subset adalah dokumen turunan tersendiri dengan row count, count per band/status/reason, hash output sendiri, nomor baris asal, hash manifest/records induk, dan disclaimer. Semua flag approval/serving/calibration/taxonomy sumber dipertahankan.

- Induk: 50.640 baris, `records.jsonl` 201.314.040 byte, SHA-256 `a1e283d9a8b1faf785a0cc95eae68d68228d0e8cc27b3240d4f47da7ba1aefb1` (dibaca dan dicocokkan dalam persiapan ini).
- Subset: `records.jsonl` 321.486 byte; SHA-256 `9f41adde866ccc6d35bdd347c77d7a062e41bb98cf0ce397c2c5b42f34e5e187`. Semua 79 record lulus K-04 Draft7 + FormatChecker dan `validate_prediction_import` dengan batas API lokal. Validasi ini murni; **tidak ada impor/persistensi**.
- `api/config.py` default dan nilai efektif sesi lokal: 100.000 record; manifest 1.048.576 byte; HTTP 26.214.400 byte; artifact worker 209.715.200 byte. Semua dapat dioverride environment; bukan klaim nilai deployment.
- `api/model_predictions.py` membatasi Content-Length request dan ukuran canonical records dengan batas HTTP; manifest dibatasi berdasarkan serialisasi canonical, bukan sekadar ukuran file. Validator checksum memakai JSON terurut + newline, bukan sembarang format JSONL.
- Form `web/src/App.tsx` membaca manifest JSON dan records JSONL lalu mengirim JSON ke `/model-predictions/runs/import`. Subset portabel mempunyai manifest 4.547 byte dan JSON body compact setara form 310.905 byte: **layak dari sisi format/ukuran dan pure validator**. Jangan memasangkan subset dengan manifest induk (row count/checksum salah). ZIP tidak dipilih pada form.
- Keberhasilan form **belum dibuktikan**: membutuhkan akun admin/analyst, model registry dan Golden Customer UUID yang ada pada DB target, batas proxy/deployment, serta koneksi berizin. UUID induk tidak dipetakan ulang ke demo100. Approval/serving tetap false. Import subset membentuk run review subset tersendiri, bukan full evaluation.
- Induk terlalu besar untuk form HTTP default; ZIP yang kecil tidak mengubah limit JSON terdekompresi. Jalur worker berbasis file mungkin sesuai ukuran artifact, tetapi memerlukan root/worker/DB yang sah; tidak dijalankan di sini.

Generator opsional `scripts/build_churn_review_sample.py` menolak output di repo atau direktori output yang sudah ada. Jalankan dari checkout dengan dev dependencies, menggunakan output baru di temp yang disetujui:

```powershell
.venv\Scripts\python.exe -m scripts.build_churn_review_sample artifacts/predictions/churn_contract_dev_20260906_v4_staged_reasons_r2 <approved-temp-output-directory>
```

Generator tidak memodifikasi induk. Hasil baru mempunyai manifest provenance sendiri; hash manifest dapat berbeda dari subset awal karena detail provenance, bukan perubahan baris sumber. Verifikasi checksum dan pure validator lagi sebelum transfer. Tidak ada izin promosi/serving yang diberikan oleh proses ini.
