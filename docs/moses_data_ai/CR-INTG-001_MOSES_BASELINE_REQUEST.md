# CR-INTG-001 — usulan menambah kontrak Moses ke baseline

**Status implementasi: PROPOSED.** Pengguna melaporkan pada sesi ini bahwa mentor sudah menyetujui dalam mentoring. Referensi tertulis dan rincian keputusan K-12/versi belum dilampirkan, sehingga manifest belum diubah; laporan pengguna ini bukan izin model/produksi. ID ini ID usulan; Christ perlu memastikan tidak bentrok dengan CR lain. Pengajuan ini tidak mengubah kontrak, manifest beku, producer, consumer, atau status pelanggan/model.

| Field | Isi |
|---|---|
| Tanggal | 3 Desember 2026 |
| Pemohon | Moses (data/AI) |
| Kontrak terdampak | Cakupan baseline: tambah K-01–K-05; tentukan representasi K-12 |
| Jenis | Usulan minor, perlu konfirmasi mentor/Christ: perluasan cakupan tanpa perubahan isi schema |
| Sebelum | INTG-v1.0 memuat K-06–K-11 saja |
| Sesudah yang diminta | INTG-v1.1 memasukkan lima schema Moses yang sudah ada; keputusan eksplisit tentang cara membekukan K-12 |
| Alasan | Melengkapi inventaris dan penjagaan perubahan lintas tim; bukan membuat producer memenuhi FRD secara otomatis |
| Kompatibel mundur | Tidak ada perubahan payload/runtime yang diminta; format manifest/tes perlu diperluas setelah disetujui |
| Persetujuan mentor | Dilaporkan pengguna dalam mentoring pada sesi ini; lingkup spesifik CR dan bukti tertulis belum diterima/dicatat, sehingga belum cukup untuk mengubah manifest beku |
| Versi baru | INTG-v1.1, USULAN, belum diterapkan |

## Bukti file sudah ada

Schema ini ada di main sejak commit `9ee9a47` (PR #85), sebelum baseline Christ. Pernyataan historis bahwa file belum ada di salinan Christ bukan bukti file hilang dari main. Tidak menulis ulang dokumen historis Christ.

SHA-256 JSON kanonik dihitung ulang pada pengajuan ini dengan metode baseline (sort_keys=True, separators=(',', ':'), ensure_ascii=False, UTF-8):

| ID | File dalam contracts/ | SHA-256 kanonik |
|---|---|---|
| K-01 | K-01_golden_customer_id.json | 01dade029b4fc3ed8be6686f865c515106ceb75473783457a8513a0c47169df1 |
| K-02 | K-02_catalogue_item.json | fe44a8f8b98d8476dd3051c69113c8a61b4e37beb7fcc05878ec999a9e49462a |
| K-03 | K-03_feature_definition.json | cac9c9289c6aef404b231235d233d3724b9ab002f1d3b3e8a7ea061d18476af1 |
| K-04 | K-04_prediction_record.json | dd4ff8c7597ae7f0f63e254088a4555c16dbf138c957b7b6301e4ea40149c728 |
| K-05 | K-05_segment_membership.json | 24744b9718ceee5adcd6ff8d3c69f8069d206f407c78b43678999646be0c2842 |

## K-12 bukan file JSON Schema

K-12 saat ini adalah fixture legacy `fixtures/intg_v1/`, bukan `contracts/K-12*.json`. Manifest `fixtures/intg_v1/generation_manifest.json` menyimpan checksum delapan CSV sumber dan metadata ground truth; ground truth tidak boleh menjadi input serving atau dibagikan sebagai pemetaan identitas. SHA-256 byte manifest: `16cd9abdfb8a195ae98fb05649a39c6fbd75c020c4ef0e9f893dcdbbb11eed88` (metode berbeda dari hash kanonik schema; jangan dicampur).

Keputusan yang diminta: izinkan entri fixture terpisah (path, hash manifest, metode hash, versi) serta tes checksum CSV sumber, atau tetapkan format lain melalui CR ini. Jangan membuat schema K-12 kosong hanya demi jumlah dua belas. Paket demo schema-v2 PR #94 adalah turunan `inbound/2026-09-06`, **bukan** pengganti diam-diam fixture K-12 legacy. Format baru tidak ditambahkan ke manifest sebelum keputusan tertulis.

## Dampak dan batas yang sengaja dipertahankan

- Moses: schema dan tes K-01–K-05/K-12; sesudah persetujuan, perbarui manifest/tes tanpa menulis ulang artefak historis.
- Christ: konfirmasi cakupan, representasi K-12, klasifikasi minor, nomor CR dan persetujuan mentor. K-06–K-11 tidak berubah.
- James Marvin (satu orang): pastikan consumer/API tetap kompatibel. CR tidak memerintahkan import produksi atau perubahan database.
- K-04 membakukan bentuk producer development yang mengungkap `SCHEMA_PARTIAL`; bukan menetapkan model siap serving. Field prediction_id/expiry yang belum sah tidak diisi.
- K-05 snapshot cutoff belum mempunyai valid_from/valid_to. Perluasan ini tidak mengarang periode berlaku.
- K-03 registry fitur belum menjadi GET /features atau registry persisten karena dibekukan.
- Semua identitas demo tetap PROVISIONAL; tidak ada approval serving atau UAT yang berasal dari CR.

## Rencana verifikasi dan penerapan setelah disetujui

1. Lampirkan keputusan mentor tertulis (tanggal, lingkup, referensi bukti berizin) dan keputusan representasi K-12; jangan lampirkan percakapan berisi rahasia.
2. Satu PR terpisah memperluas manifest menjadi versi yang disetujui dan memperbarui tes baseline. Pertahankan hash enam kontrak Christ, tes schema, dan pengujian terhadap keluaran producer.
3. Tes harus gagal bila salah satu schema/CSV sumber berubah tanpa pembaruan sah. Jangan sekadar menonaktifkan assertion daftar enam kontrak saat memperluasnya.
4. Jalankan:

```powershell
$env:DATABASE_URL='sqlite://'
.venv\Scripts\python.exe -m pytest tests/decision/test_contract_baseline_frozen.py tests/contracts/test_data_contracts_k01_k05.py tests/contracts/test_shared_fixture_k02_k12.py -q
```

5. Review independen, seluruh quality gate dan CI harus selesai hijau sebelum merge. Catat riwayat baseline baru; versi lama tidak ditimpa sebagai sudah menyetujui cakupan baru.

## Teks pengajuan untuk Christ/mentor

> Mohon putuskan CR-INTG-001: perluas baseline menjadi INTG-v1.1 dengan K-01–K-05 yang sudah ada di main, tanpa mengubah schema. Untuk K-12, mohon setujui representasi fixture terpisah beserta hash manifest dan checksum sumber karena bukan JSON Schema. K-04 tetap development/SCHEMA_PARTIAL dan K-05 tetap snapshot; ini tidak menyetujui model/serving. Hash, dampak, dan tes ada dalam dokumen ini. Sebelum persetujuan tertulis, manifest beku tetap tidak diubah.
