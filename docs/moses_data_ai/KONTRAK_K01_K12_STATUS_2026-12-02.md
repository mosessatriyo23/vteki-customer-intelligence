# Status Kontrak Integrasi K-01 s/d K-12 — 2 Desember 2026

**Penyusun:** Moses. **Acuan:** FRD §15 (Tabel 31) dan TRD §19 (Tabel 32), sesuai ringkasan dari Christ. Dokumen FRD/TRD aslinya tidak ada di repo, jadi skema di bawah ditulis dari **apa yang kode benar-benar hasilkan**, lalu diuji terhadap data nyata. Persetujuan mentor untuk kontrak-kontrak ini: **[PENDING]**.

## Ringkasan

| Kontrak | File | Pemilik | Diuji terhadap data nyata |
|---|---|---|---|
| K-01 Golden Customer ID | `contracts/K-01_golden_customer_id.json` | Moses | Enum status = CHECK constraint DB |
| K-02 Product/Service | `contracts/K-02_catalogue_item.json` | bersama | 160 item `fixtures/intg_v1/catalogue_items.csv` |
| K-03 Feature Definition | `contracts/K-03_feature_definition.json` | Moses | Keluaran `FeatureRegistry` |
| K-04 Prediksi Churn | `contracts/K-04_prediction_record.json` | Moses | Keluaran `prediction_contract.build_record` (50.640 baris dev lulus secara lokal) |
| K-05 Segment Membership | `contracts/K-05_segment_membership.json` | Moses | Keluaran `build_segments` dari generator |
| K-06 s/d K-11 | sudah ada | Christ / bersama | — |
| K-12 Fixture Bersama | `fixtures/intg_v1/` (sudah ada) | bersama | Checksum, volume, 2.000 Golden Customer |

Tes: `tests/contracts/test_data_contracts_k01_k05.py`, `tests/contracts/test_shared_fixture_k02_k12.py`.

## Temuan yang perlu diketahui tim

1. **K-01: tidak ada status `MERGED`.** Database hanya mengizinkan `PROVISIONAL`, `REVIEW_REQUIRED`, `APPROVED`, `REJECTED`. Identitas yang digabung tetap `APPROVED` dan ditandai lewat `merged_into_golden_id`. Konsumen yang ingin menyaring identitas hasil merge harus memeriksa kolom itu, bukan status.
2. **K-04 belum memenuhi FRD.** Producer belum menerbitkan `prediction_id` dan `valid_until`, kalibrasi belum menggeneralisasi, dan taxonomy alasan belum disetujui. Karena itu semua baris `SCHEMA_PARTIAL`, `serving_ready=false`, `approved=false`. Skema mencatat keadaan ini apa adanya. Hanya komponen CHURN yang tercakup; propensity, CLV, dan lifecycle score belum punya producer yang disetujui.
3. **K-05 belum punya `valid_from`/`valid_to`.** Data disimpan sebagai snapshot per `cutoff_at`. Periode berlaku tidak dikarang di skema. Aturan lifecycle berstatus usulan (`lifecycle-proposed-1.2`). `recency_days` kosong hanya sah untuk `NEW` atau `NEVER_TRANSACTED` (ditemukan saat uji pada data generator).
4. **K-03 belum persisten.** Registri fitur masih in-memory dan belum ada endpoint `GET /features` (TRD I-03).
5. **K-12 sudah ada tetapi sebelumnya tidak dipakai tes mana pun.** Sekarang checksum, volume tabel, jumlah 2.000 Golden Customer, dan pemisahan ground truth dijaga tes. Tujuh skenario uji khusus (TRD I-14) belum terdokumentasi di folder fixture.
6. **K-02:** skema mengikuti kontrak ingesti `catalogue_items.csv`. Endpoint `GET /products` / `GET /services` (TRD I-02) belum ada.

## Yang tidak diklaim

Skema valid dan tes lulus **tidak** berarti kontrak disetujui, siap produksi, atau memenuhi FRD. Endpoint TRD I-01..I-05 yang belum ada tidak dibuat di sini.
